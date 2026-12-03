from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.db.models import IndustrySector, OrganizationSize, User
from app.schemas.assessments import DEFAULT_KB_VERSION, KnowledgeBaseOption
from app.schemas.organizations import CatalogOption
from app.security.auth import get_current_user
from app.services.knowledge_bases import knowledge_base_summaries


router = APIRouter(prefix="/reference-data", tags=["reference data"])


@router.get("/industry-sectors", response_model=list[CatalogOption])
def list_industry_sectors(
    db: Session = Depends(get_db_session),
    _user: User = Depends(get_current_user),
) -> list[CatalogOption]:
    rows = db.scalars(
        select(IndustrySector).order_by(
            case((IndustrySector.code == "other", 1), else_=0),
            IndustrySector.label,
            IndustrySector.code,
        )
    ).all()
    return [CatalogOption(code=row.code, label=row.label) for row in rows]


@router.get("/organization-sizes", response_model=list[CatalogOption])
def list_organization_sizes(
    db: Session = Depends(get_db_session),
    _user: User = Depends(get_current_user),
) -> list[CatalogOption]:
    rows = db.scalars(
        select(OrganizationSize).order_by(
            OrganizationSize.sort_order,
            OrganizationSize.label,
            OrganizationSize.code,
        )
    ).all()
    return [CatalogOption(code=row.code, label=row.label) for row in rows]


@router.get("/knowledge-bases", response_model=list[KnowledgeBaseOption])
def list_knowledge_bases(
    _user: User = Depends(get_current_user),
) -> list[KnowledgeBaseOption]:
    """The question sets an assessment can be started with (AGRC-172), in registration order."""
    try:
        summaries = knowledge_base_summaries()
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The assessment knowledge bases are unavailable.",
        ) from exc
    return [
        KnowledgeBaseOption(
            kb_version=summary.kb_version,
            title=summary.title,
            is_default=summary.kb_version == DEFAULT_KB_VERSION,
            is_provisional=summary.is_provisional,
            question_count=summary.question_count,
            control_count=summary.control_count,
        )
        for summary in summaries
    ]
