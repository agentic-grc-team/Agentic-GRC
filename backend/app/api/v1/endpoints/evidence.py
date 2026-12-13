from fastapi import APIRouter, File, UploadFile, HTTPException, Depends, Form, Query, Response
from sqlalchemy.orm import Session
import hashlib
import shutil
import os
import uuid
import pdfplumber
import pandas as pd
from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.api.v1.dependencies import get_db_session
from app.db.models import EVIDENCE_MAX_BYTES, User
from app.schemas.evidence import EvidenceControlLinkCreate, EvidenceControlLinkRead, EvidenceFileRead
from app.security.auth import get_current_user
from app.api.v1.endpoints.organizations import _active_membership
from app.services.assessments import get_assessment
from app.services.evidence import list_evidence_files, store_evidence_file
from app.services.evidence_links import (
    ControlNotFoundError,
    EvidenceAssessmentMismatchError,
    EvidenceNotFoundError,
    document_reference,
    link_evidence_to_control,
    list_evidence_for_control,
    list_links_for_assessment,
    unlink_evidence_from_control,
    resolve_requested_evidence_controls,
)
from app.services.interviews import require_active_evidence_request
from app.services.passage_matching import TABLE_CELL_SEPARATOR, _is_heading

router = APIRouter()

UPLOAD_DIR = "uploaded_evidence"
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".docx", ".csv", ".xlsx"}
MAX_FILE_SIZE = EVIDENCE_MAX_BYTES

def _is_docx_heading(paragraph: Paragraph) -> bool:
    style = (paragraph.style.name if paragraph.style is not None else "") or ""
    return style.lower().startswith(("heading", "title", "título", "titulo", "encabezado"))


def _cell_text(cell) -> str:
    # A cell can hold several paragraphs; they stay on the row's line so the row is one passage.
    return " / ".join(line.strip() for line in cell.text.splitlines() if line.strip())


def _docx_text(doc) -> str:
    """Body paragraphs and tables in document order (AGRC-208, AGRC-273).

    Policies keep control matrices and RACI tables in Word tables, so each table row becomes its
    own passage ("cell | cell | cell", separated by blank lines): a match points at the row, not
    at the whole table, and the row keeps the section of the heading above the table. A paragraph
    in a Word heading style ends with ":" when it would not otherwise be read as a heading, so
    passage matching (HU-12) knows the section of the paragraphs and tables under it.
    """
    parts: list[str] = []
    for element in doc.element.body.iterchildren():
        if isinstance(element, CT_P):
            paragraph = Paragraph(element, doc)
            line = paragraph.text
            if line.strip() and _is_docx_heading(paragraph) and not _is_heading(line):
                line = line.rstrip() + ":"
                if not _is_heading(line):
                    line = paragraph.text  # too long for a heading: keep it as text
            # Blank paragraphs delimit independent passages for HU-12.
            parts.append(line)
        elif isinstance(element, CT_Tbl):
            table = Table(element, doc)
            # row.cells repeats the same XML cell for merged grid positions.
            # Deduplicate by cell identity, not by text.
            seen_cells = set()
            for row in table.rows:
                values = []
                for cell in row.cells:
                    if cell._tc in seen_cells:
                        continue
                    seen_cells.add(cell._tc)
                    values.append(_cell_text(cell))
                if any(values):
                    # A blank line before and after keeps every row a passage of its own.
                    if parts and parts[-1] != "":
                        parts.append("")
                    parts.extend([TABLE_CELL_SEPARATOR.join(values), ""])
    return "\n".join(parts)


def extract_text(file_path: str, extension: str) -> str:
    text = ""
    try:
        if extension == ".txt":
            with open(file_path, "r", encoding="utf-8") as f:
                text = f.read()
        elif extension == ".pdf":
            # Pages are separated by a form feed, so passage matching (HU-12) can tell the page.
            with pdfplumber.open(file_path) as pdf:
                text = "\f".join(page.extract_text() or "" for page in pdf.pages)
        elif extension == ".docx":
            text = _docx_text(Document(file_path))
        elif extension == ".csv":
            df = pd.read_csv(file_path)
            text = df.to_string(index=False)
        elif extension == ".xlsx":
            df = pd.read_excel(file_path, engine="openpyxl")
            text = df.to_string(index=False)
    except Exception as e:
        raise ValueError(f"Extraction failed: {str(e)}")
    
    if not text.strip():
        raise ValueError("Document contains no readable text.")

    # Keep leading form feeds: they stand for empty first pages and keep the page numbers right.
    return text.strip(" \t\r\n")

def _remove_file(path: str) -> None:
    if os.path.exists(path):
        os.remove(path)


def _sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stored:
        for chunk in iter(lambda: stored.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@router.post("/")
async def upload_evidence(
    organization_id: str = Form(...),
    assessment_id: str | None = Form(None),
    interview_session_id: uuid.UUID | None = Form(None),
    evidence_request_turn_id: uuid.UUID | None = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
):
    try:
        org_uuid = uuid.UUID(organization_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid organization ID format.")

    membership = _active_membership(db, org_uuid, user.id)
    if not membership:
        raise HTTPException(status_code=403, detail="Forbidden: Active membership required.")

    assessment_uuid = None
    if assessment_id:
        try:
            assessment_uuid = uuid.UUID(assessment_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid assessment ID format.")
        if get_assessment(db, org_uuid, assessment_uuid) is None:
            raise HTTPException(status_code=404, detail="Assessment not found.")
    from_interview = (
        interview_session_id is not None or evidence_request_turn_id is not None
    )
    if from_interview and (
        assessment_uuid is None
        or interview_session_id is None
        or evidence_request_turn_id is None
    ):
        raise HTTPException(
            status_code=422,
            detail="Interview evidence requires an assessment, session, and evidence request.",
        )
    if file.size and file.size > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File exceeds 10MB limit.")

    original_filename = os.path.basename((file.filename or "").replace("\\", "/")).strip()
    file_extension = os.path.splitext(original_filename)[1].lower()
    
    if file_extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Format not allowed: {file_extension}.")
    safe_filename = f"{org_uuid}_{uuid.uuid4()}{file_extension}"
    file_location = os.path.join(UPLOAD_DIR, safe_filename)

    try:
        with open(file_location, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        size_bytes = os.path.getsize(file_location)
        if size_bytes > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail="File exceeds 10MB limit.")

        extracted_text = extract_text(file_location, file_extension)
        controls = []
        if from_interview:
            require_active_evidence_request(
                db, org_uuid, assessment_uuid, interview_session_id,
                evidence_request_turn_id, user,
            )
            controls = resolve_requested_evidence_controls(
                db, org_uuid, assessment_uuid, evidence_request_turn_id,
            )
            if not controls:
                raise HTTPException(
                    status_code=409,
                    detail="This evidence request does not identify any in-scope controls.",
                )
        record = store_evidence_file(
            db,
            organization_id=org_uuid,
            uploaded_by_user_id=user.id,
            assessment_id=assessment_uuid,
            original_filename=original_filename[:255],
            stored_filename=safe_filename,
            content_type=file.content_type[:255] if file.content_type else None,
            file_extension=file_extension,
            size_bytes=size_bytes,
            sha256=_sha256_of(file_location),
            extracted_text=extracted_text,
            commit=not from_interview,
        )
        for control in controls:
            link_evidence_to_control(
                db,
                org_uuid,
                record.id,
                control.id,
                user.id,
                commit=False,
            )
        if from_interview:
            db.commit()

    except HTTPException:
        db.rollback()
        _remove_file(file_location)
        raise
    except ValueError as ve:
        db.rollback()
        _remove_file(file_location)
        raise HTTPException(status_code=422, detail=str(ve))
    except Exception:
        db.rollback()
        _remove_file(file_location)
        raise HTTPException(status_code=500, detail="Internal server error.")

    return {
        "info": "File uploaded and parsed successfully.", 
        "id": str(record.id),
        "original_filename": record.original_filename,
        "stored_filename": safe_filename,
        "organization_id": str(org_uuid),
        "assessment_id": str(assessment_uuid) if assessment_uuid else None,
        "size_bytes": size_bytes,
        "sha256": record.sha256,
        "extracted_content_preview": extracted_text[:500]
    }


@router.get("/", response_model=list[EvidenceFileRead])
def read_evidence_files(
    organization_id: uuid.UUID = Query(...),
    assessment_id: uuid.UUID | None = Query(None),
    assessment_control_id: uuid.UUID | None = Query(None),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
):
    if not _active_membership(db, organization_id, user.id):
        raise HTTPException(status_code=403, detail="Forbidden: Active membership required.")
    if assessment_id is not None and get_assessment(db, organization_id, assessment_id) is None:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    if assessment_control_id is not None:
        return list_evidence_for_control(db, organization_id, assessment_control_id, assessment_id)
    return list_evidence_files(db, organization_id, assessment_id)


def _link_read(link) -> EvidenceControlLinkRead:
    return EvidenceControlLinkRead(
        id=link.id,
        organization_id=link.organization_id,
        assessment_id=link.assessment_id,
        assessment_control_id=link.assessment_control_id,
        evidence_file_id=link.evidence_file_id,
        linked_by_user_id=link.linked_by_user_id,
        created_at=link.created_at,
        reference=document_reference(link.evidence_file_id),
    )


@router.get("/links", response_model=list[EvidenceControlLinkRead])
def read_assessment_links(
    organization_id: uuid.UUID = Query(...),
    assessment_id: uuid.UUID = Query(...),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
):
    if not _active_membership(db, organization_id, user.id):
        raise HTTPException(status_code=403, detail="Forbidden: Active membership required.")
    if get_assessment(db, organization_id, assessment_id) is None:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    return [
        _link_read(link)
        for link in list_links_for_assessment(db, organization_id, assessment_id)
    ]


@router.post("/{evidence_id}/controls", response_model=EvidenceControlLinkRead)
def link_evidence(
    evidence_id: uuid.UUID,
    data: EvidenceControlLinkCreate,
    response: Response,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
):
    if not _active_membership(db, data.organization_id, user.id):
        raise HTTPException(status_code=403, detail="Forbidden: Active membership required.")
    try:
        link, created = link_evidence_to_control(
            db, data.organization_id, evidence_id, data.assessment_control_id, user.id
        )
    except (EvidenceNotFoundError, ControlNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error))
    except EvidenceAssessmentMismatchError as error:
        raise HTTPException(status_code=409, detail=str(error))
    response.status_code = 201 if created else 200
    return _link_read(link)


@router.delete("/{evidence_id}/controls/{assessment_control_id}", status_code=204)
def unlink_evidence(
    evidence_id: uuid.UUID,
    assessment_control_id: uuid.UUID,
    organization_id: uuid.UUID = Query(...),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
):
    if not _active_membership(db, organization_id, user.id):
        raise HTTPException(status_code=403, detail="Forbidden: Active membership required.")
    if not unlink_evidence_from_control(db, organization_id, evidence_id, assessment_control_id):
        raise HTTPException(status_code=404, detail="Link not found.")
    return Response(status_code=204)
