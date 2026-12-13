# Standard Helvetica fonts cover Windows-1252 (all Spanish characters). Characters outside it (e.g. "ć", "č") would need an embedded TTF font — follow-up if client names require it.

from io import BytesIO
from datetime import datetime, timezone
import xml.sax.saxutils as saxutils

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.shapes import Drawing
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.schemas.report import (
    ASSESSMENT_STATUS_LABELS,
    STATUS_LABELS,
    AssessmentComparison,
    ComplianceSummary,
    ReportSignatureStamp,
    ReportView,
)
from app.schemas.gaps import GapList
from app.schemas.risk_plan import RemediationByRisk
from app.schemas.roadmap import RemediationRoadmap
from app.services.reports.i18n import report_language
from app.services.reports.i18n import translate as _t
from app.services.reports.i18n import translate_text
from app.services.risk_plan import NO_RISK_NAMED, build_remediation_by_risk
from app.services.roadmap import build_roadmap

CHANGE_LABELS = {
    "improved": "Improved",
    "declined": "Declined",
    "unchanged": "Unchanged",
    "not_comparable": "Not comparable",
}


def _compliance_text(compliance: ComplianceSummary | None) -> str:
    if compliance is None or not compliance.available:
        return _t("Unavailable (no Implemented, Partially implemented or Not implemented final result yet)")
    return _t(
        "{pct}% (score {numerator} of {denominator} eligible final results)",
        pct=compliance.value_pct,
        numerator=f"{compliance.numerator:g}",
        denominator=compliance.denominator,
    )


def _status_text(status: str) -> str:
    if status == "pending":
        return _t("Pending review")
    return _t(STATUS_LABELS.get(status, status))


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.0f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def _escape(text: str | None) -> str:
    if text is None:
        return ""
    return saxutils.escape(str(text))


def _to_utc(ts: datetime) -> datetime:
    # Naive datetimes are treated as already being in UTC.
    return ts.astimezone(timezone.utc) if ts.tzinfo is not None else ts


def _fmt_timestamp(ts: datetime) -> str:
    return _to_utc(ts).strftime("%Y-%m-%d %H:%M UTC")


def _fmt_date(ts: datetime) -> str:
    return _to_utc(ts).strftime("%Y-%m-%d")


def _make_page_callback(view: ReportView):
    def callback(canvas, doc):
        canvas.saveState()

        # Header for demo data
        if view.is_demo_data:
            canvas.setFont("Helvetica-Bold", 8)
            canvas.setFillColor(colors.HexColor("#b91c1c"))
            canvas.drawCentredString(
                A4[0] / 2.0, A4[1] - 1.2 * cm, _t("DEMO DATA — not a real assessment")
            )

        # Footer on every page
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#475569"))
        timestamp_str = _fmt_timestamp(view.generated_at)

        footer_y = 1.0 * cm
        canvas.drawString(2 * cm, footer_y, _t("Agentic GRC — Confidential"))
        canvas.drawCentredString(A4[0] / 2.0, footer_y, timestamp_str)
        canvas.drawRightString(
            A4[0] - 2 * cm, footer_y, _t("Page {number}", number=canvas.getPageNumber())
        )

        canvas.restoreState()

    return callback


def _verification_qr(url: str) -> Drawing:
    widget = QrCodeWidget(url)
    x1, y1, x2, y2 = widget.getBounds()
    size = 2.2 * cm
    drawing = Drawing(
        size, size, transform=[size / (x2 - x1), 0, 0, size / (y2 - y1), 0, 0]
    )
    drawing.add(widget)
    return drawing


def render_report_pdf(
    view: ReportView,
    comparison: AssessmentComparison | None = None,
    signature_stamp: ReportSignatureStamp | None = None,
    gap_list: GapList | None = None,
    language: str = "en",
) -> bytes:
    """Render the report PDF. `language` ("en" or "es", AGRC-275) changes only the fixed text:
    labels, section titles, status names and the remediation templates. The data is the same."""
    with report_language(language):
        return _render_report_pdf(view, comparison, signature_stamp, gap_list, language)


def _render_report_pdf(
    view: ReportView,
    comparison: AssessmentComparison | None,
    signature_stamp: ReportSignatureStamp | None,
    gap_list: GapList | None,
    language: str,
) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        lang=language,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
    )

    styles = getSampleStyleSheet()

    # Custom styles
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=24,
        textColor=colors.HexColor("#0f172a"),
        alignment=0,
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=12,
        leading=16,
        textColor=colors.HexColor("#334155"),
        spaceAfter=4,
    )
    timestamp_style = ParagraphStyle(
        "ReportTimestamp",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#64748b"),
        spaceAfter=10,
    )
    section_heading_style = ParagraphStyle(
        "ReportSectionHeading",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=17,
        textColor=colors.HexColor("#0f172a"),
        spaceBefore=14,
        spaceAfter=8,
        keepWithNext=True,
    )
    body_style = ParagraphStyle(
        "ReportBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#1e293b"),
        spaceAfter=6,
    )
    italic_style = ParagraphStyle(
        "ReportItalic",
        parent=body_style,
        fontName="Helvetica-Oblique",
        textColor=colors.HexColor("#475569"),
    )
    notice_style = ParagraphStyle(
        "ReportNotice",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#b45309"),
        backColor=colors.HexColor("#fef3c7"),
        borderColor=colors.HexColor("#f59e0b"),
        borderWidth=0.5,
        borderPadding=6,
        spaceBefore=6,
        spaceAfter=12,
    )
    table_cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor("#1e293b"),
    )
    table_cell_bold = ParagraphStyle(
        "TableCellBold",
        parent=table_cell_style,
        fontName="Helvetica-Bold",
        textColor=colors.HexColor("#0f172a"),
    )
    table_header_style = ParagraphStyle(
        "TableHeader",
        parent=table_cell_style,
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor("#0f172a"),
    )
    result_heading_style = ParagraphStyle(
        "ResultHeading",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#0f172a"),
        spaceBefore=8,
        spaceAfter=3,
        keepWithNext=True,
    )

    story = []

    # 1. Title block (the DEMO DATA notice is drawn in the page header by the page callback)
    story.append(Paragraph(_t("NIST CSF 2.0 Assessment Report"), title_style))
    story.append(Paragraph(_escape(view.organization.name), subtitle_style))
    story.append(Paragraph(_escape(view.assessment.title), subtitle_style))
    story.append(
        Paragraph(_t("Generated {when}", when=_fmt_timestamp(view.generated_at)), timestamp_style)
    )

    if signature_stamp is not None:
        verification_text = Paragraph(
            (
                _t("<b>Digitally signed on behalf of Aligo</b>")
                + "<br/>"
                + _t("Approved by: {name}", name=_escape(signature_stamp.approval_name))
                if signature_stamp.approval_name is not None
                else _t("<b>Digitally signed by Agentic GRC</b>")
            )
            + "<br/>"
            + _t("Finalized by: {who}", who=_escape(signature_stamp.finalized_by))
            + "<br/>"
            + _t("Report version: {version}", version=signature_stamp.version_no)
            + "<br/>"
            + _t("Signed: {when}", when=_fmt_timestamp(signature_stamp.signed_at))
            + "<br/>"
            + _t("Verification ID: {id}", id=_escape(str(signature_stamp.report_id)))
            + "<br/>"
            + _t("Key ID: {key}", key=_escape(signature_stamp.key_id))
            + "<br/>"
            + _t("Any modification made after signing invalidates this signature.")
            + "<br/>"
            + f'<link href="{_escape(signature_stamp.verification_url)}" color="#047857"><u>'
            + _t("Verify this report")
            + "</u></link>",
            body_style,
        )
        verification_table = Table(
            [[verification_text, _verification_qr(signature_stamp.verification_url)]],
            colWidths=[13.2 * cm, 2.6 * cm],
        )
        verification_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#ecfdf5")),
                    ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#10b981")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(verification_table)
        story.append(Spacer(1, 8))

    if view.summary.pending > 0:
        notice_text = _t(
            "This report contains {count} control(s) pending expert review. "
            "They are listed separately and are not presented as final results.",
            count=view.summary.pending,
        )
        story.append(Paragraph(notice_text, notice_style))

    story.append(Spacer(1, 8))

    # Standard table style for grid tables
    grid_table_style = TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
    )

    kv_table_style = TableStyle(
        [
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f8fafc")),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
    )

    # 2. "1. Organization and assessment"
    story.append(Paragraph(_t("1. Organization and assessment"), section_heading_style))

    started_str = (
        _fmt_timestamp(view.assessment.started_at)
        if view.assessment.started_at
        else "—"
    )
    completed_str = (
        _fmt_timestamp(view.assessment.completed_at)
        if view.assessment.completed_at
        else "—"
    )

    status_label = _t(ASSESSMENT_STATUS_LABELS.get(view.assessment.status, view.assessment.status))

    org_assessment_data = [
        [
            Paragraph(_t("Organization"), table_cell_bold),
            Paragraph(_escape(view.organization.name), table_cell_style),
        ],
        [
            Paragraph(_t("Sector"), table_cell_bold),
            Paragraph(_escape(view.organization.sector), table_cell_style),
        ],
        [
            Paragraph(_t("Size"), table_cell_bold),
            Paragraph(_escape(view.organization.size), table_cell_style),
        ],
        [
            Paragraph(_t("Assessment"), table_cell_bold),
            Paragraph(_escape(view.assessment.title), table_cell_style),
        ],
        [
            Paragraph(_t("Framework"), table_cell_bold),
            Paragraph(_escape(view.assessment.framework), table_cell_style),
        ],
        [
            Paragraph(_t("Knowledge base version"), table_cell_bold),
            Paragraph(_escape(view.assessment.kb_version), table_cell_style),
        ],
        [
            Paragraph(_t("Assessment status"), table_cell_bold),
            Paragraph(_escape(status_label), table_cell_style),
        ],
        [
            Paragraph(_t("Started"), table_cell_bold),
            Paragraph(_escape(started_str), table_cell_style),
        ],
        [
            Paragraph(_t("Completed"), table_cell_bold),
            Paragraph(_escape(completed_str), table_cell_style),
        ],
    ]
    org_table = Table(org_assessment_data, colWidths=[5.0 * cm, 12.0 * cm])
    org_table.setStyle(kv_table_style)
    story.append(org_table)
    story.append(Spacer(1, 10))

    # 3. "2. Scope"
    story.append(Paragraph(_t("2. Scope"), section_heading_style))
    scope_intro = _t(
        "This assessment covers {count} NIST CSF 2.0 subcategories. "
        "Only results reviewed by an Aligo consultant are presented as final.",
        count=len(view.scope),
    )
    story.append(Paragraph(scope_intro, body_style))

    scope_data = [
        [
            Paragraph(_t("Control"), table_header_style),
            Paragraph(_t("Name"), table_header_style),
        ]
    ]
    for item in view.scope:
        scope_data.append(
            [
                Paragraph(_escape(item.code), table_cell_bold),
                Paragraph(_escape(item.title), table_cell_style),
            ]
        )
    scope_table = Table(scope_data, colWidths=[3.0 * cm, 14.0 * cm], repeatRows=1)
    scope_table.setStyle(grid_table_style)
    story.append(scope_table)
    story.append(Spacer(1, 10))

    # 4. "3. Summary"
    story.append(Paragraph(_t("3. Summary"), section_heading_style))
    compliance = view.summary.compliance
    summary_data = [
        [
            Paragraph(_t("Compliance"), table_cell_bold),
            Paragraph(_escape(_compliance_text(compliance)), table_cell_bold),
        ],
        [
            Paragraph(_t("Controls in scope"), table_cell_bold),
            Paragraph(str(view.summary.controls_in_scope), table_cell_style),
        ],
        [
            Paragraph(_t("Final results"), table_cell_bold),
            Paragraph(str(len(view.results)), table_cell_style),
        ],
        [
            Paragraph(_t("Final results with evidence pending"), table_cell_bold),
            Paragraph(str(view.summary.final_with_evidence_pending), table_cell_style),
        ],
        [
            Paragraph(_t("Exclusions"), table_cell_bold),
            Paragraph(str(len(view.exclusions)), table_cell_style),
        ],
        [
            Paragraph(_t("Pending review"), table_cell_bold),
            Paragraph(str(view.summary.pending), table_cell_style),
        ],
        [
            Paragraph(_t("Coverage"), table_cell_bold),
            Paragraph(f"{view.summary.coverage_pct}%", table_cell_style),
        ],
        [
            Paragraph(_t("Implemented"), table_cell_bold),
            Paragraph(
                str(view.summary.status_counts.get("implemented", 0)), table_cell_style
            ),
        ],
        [
            Paragraph(_t("Partially implemented"), table_cell_bold),
            Paragraph(
                str(view.summary.status_counts.get("partially_implemented", 0)),
                table_cell_style,
            ),
        ],
        [
            Paragraph(_t("Not implemented"), table_cell_bold),
            Paragraph(
                str(view.summary.status_counts.get("not_implemented", 0)),
                table_cell_style,
            ),
        ],
        [
            Paragraph(_t("Not assessed"), table_cell_bold),
            Paragraph(
                str(view.summary.status_counts.get("not_assessed", 0)), table_cell_style
            ),
        ],
    ]
    summary_table = Table(summary_data, colWidths=[7.0 * cm, 10.0 * cm])
    summary_table.setStyle(kv_table_style)
    story.append(summary_table)
    if compliance is not None:
        story.append(Spacer(1, 4))
        story.append(
            Paragraph(
                _escape(
                    _t(compliance.definition)
                    + " "
                    + _t(
                        "Outside the figure: {not_applicable} not applicable, {not_assessed} not assessed, "
                        "{pending} pending review.",
                        not_applicable=compliance.excluded_not_applicable,
                        not_assessed=compliance.not_assessed,
                        pending=compliance.pending,
                    )
                ),
                italic_style,
            )
        )
    story.append(Spacer(1, 10))

    # 5. "4. Reviewed results"
    story.append(Paragraph(_t("4. Reviewed results"), section_heading_style))
    if not view.results:
        story.append(Paragraph(_t("No reviewed results yet."), italic_style))
    else:
        if view.summary.partially_assessed > 0:
            story.append(
                Paragraph(
                    _t(
                        "Results marked “partially assessed” rest on a question that covers only part of the "
                        "subcategory; what was left out is listed under each one (Aligo's condition on the scope)."
                    ),
                    body_style,
                )
            )
        if view.summary.final_with_evidence_pending > 0:
            story.append(
                Paragraph(
                    _t(
                        "Results marked “evidence pending” were accepted by an Aligo consultant on the basis of "
                        "the participant's statement; the supporting evidence has not been validated yet."
                    ),
                    body_style,
                )
            )
        results_data = [
            [
                Paragraph(_t("Control"), table_header_style),
                Paragraph(_t("Name"), table_header_style),
                Paragraph(_t("Status"), table_header_style),
                Paragraph(_t("Reviewed by"), table_header_style),
            ]
        ]
        for res in view.results:
            basis_text = _t("accepted") if res.basis == "accepted_agent_result" else _t("consultant version")
            rev_date = _fmt_date(res.reviewed_at)
            reviewed_by_str = f"{_t(res.reviewed_by)} ({basis_text}), {rev_date}"
            status_text = _t(res.status_label)
            if res.evidence_pending:
                status_text += " " + _t("(evidence pending)").replace(" ", "\u00a0")
            if res.partial_assessment is not None:
                status_text += " " + _t("(partially assessed)").replace(" ", "\u00a0")

            results_data.append(
                [
                    Paragraph(_escape(res.code), table_cell_bold),
                    Paragraph(_escape(res.title), table_cell_style),
                    Paragraph(_escape(status_text), table_cell_style),
                    Paragraph(_escape(reviewed_by_str), table_cell_style),
                ]
            )
        # Status column must be at least 4.2 cm wide
        results_table = Table(
            results_data,
            colWidths=[2.4 * cm, 5.2 * cm, 4.4 * cm, 5.0 * cm],
            repeatRows=1,
        )
        results_table.setStyle(grid_table_style)
        story.append(results_table)
        story.append(Spacer(1, 10))

        # Detail block for each result
        for res in view.results:
            heading_text = f"{_escape(res.code)} — {_escape(_t(res.status_label))}"
            story.append(Paragraph(heading_text, result_heading_style))

            story.append(Paragraph(_escape(res.explanation), body_style))

            if res.control_status == "not_assessed" and res.not_assessed_reason:
                story.append(
                    Paragraph(
                        _t("Reason not assessed: {reason}", reason=_escape(res.not_assessed_reason)),
                        body_style,
                    )
                )

            if res.evidence_pending:
                story.append(
                    Paragraph(
                        _t(
                            "Evidence pending validation: this status relies on a statement that has not "
                            "yet been verified."
                        ),
                        italic_style,
                    )
                )

            if res.partial_assessment is not None:
                partial = res.partial_assessment
                story.append(
                    Paragraph(
                        f"<b>{_escape(_t(partial.label))}.</b> "
                        + _t(
                            "Based on {questions}, which covers: {covered}",
                            questions=_escape(", ".join(partial.questions)),
                            covered=_escape(_t(partial.covered)),
                        ),
                        italic_style,
                    )
                )
                story.append(Paragraph(_t("Left out:"), italic_style))
                for item in partial.left_out:
                    story.append(Paragraph(f"• {_escape(_t(item))}", italic_style))

            story.append(Paragraph(_t("<b>Evidence</b>"), body_style))
            if not res.evidence and not res.linked_evidence:
                story.append(Paragraph(_t("No evidence on file."), italic_style))
            else:
                for ev in res.evidence:
                    ev_text = f"[{_escape(ev.nature)}] {_escape(ev.reference)}"
                    if ev.excerpt:
                        ev_text += f' — <i>"{_escape(ev.excerpt)}"</i>'
                    story.append(Paragraph(ev_text, body_style))
                for linked in res.linked_evidence:
                    linked_text = _t(
                        "[Uploaded file] {name} ({type}, {size}, uploaded {when})",
                        name=_escape(linked.file_name),
                        type=_escape(linked.file_type),
                        size=_escape(_format_size(linked.size_bytes)),
                        when=_fmt_timestamp(linked.uploaded_at),
                    ) + f" — <i>{_escape(_t(linked.verification_label))}</i>"
                    if linked.added_after_review:
                        linked_text += " — <i>" + _t("added after the review") + "</i>"
                    story.append(Paragraph(linked_text, body_style))

            story.append(Spacer(1, 6))

    story.append(Spacer(1, 8))

    # 6. "5. Pending review"
    story.append(Paragraph(_t("5. Pending review"), section_heading_style))
    if not view.pending:
        story.append(Paragraph(_t("No items pending review."), italic_style))
    else:
        pending_data = [
            [
                Paragraph(_t("Control"), table_header_style),
                Paragraph(_t("Name"), table_header_style),
                Paragraph(_t("Reason"), table_header_style),
            ]
        ]
        for pend in view.pending:
            pending_data.append(
                [
                    Paragraph(_escape(pend.code), table_cell_bold),
                    Paragraph(_escape(pend.title), table_cell_style),
                    Paragraph(_escape(_t(pend.reason_label)), table_cell_style),
                ]
            )
        pending_table = Table(
            pending_data, colWidths=[2.5 * cm, 7.5 * cm, 7.0 * cm], repeatRows=1
        )
        pending_table.setStyle(grid_table_style)
        story.append(pending_table)

    story.append(Spacer(1, 10))

    # 7. "6. Exclusions (not applicable)"
    story.append(Paragraph(_t("6. Exclusions (not applicable)"), section_heading_style))
    if not view.exclusions:
        story.append(Paragraph(_t("No exclusions."), italic_style))
    else:
        exclusions_data = [
            [
                Paragraph(_t("Control"), table_header_style),
                Paragraph(_t("Name"), table_header_style),
                Paragraph(_t("Justification"), table_header_style),
                Paragraph(_t("Approved by"), table_header_style),
            ]
        ]
        for exc in view.exclusions:
            app_date = _fmt_date(exc.reviewed_at)
            approved_by_str = f"{_t(exc.reviewed_by)}, {app_date}"
            exclusions_data.append(
                [
                    Paragraph(_escape(exc.code), table_cell_bold),
                    Paragraph(_escape(exc.title), table_cell_style),
                    Paragraph(_escape(exc.justification), table_cell_style),
                    Paragraph(_escape(approved_by_str), table_cell_style),
                ]
            )
        exclusions_table = Table(
            exclusions_data,
            colWidths=[2.5 * cm, 5.0 * cm, 5.5 * cm, 4.0 * cm],
            repeatRows=1,
        )
        exclusions_table.setStyle(grid_table_style)
        story.append(exclusions_table)

    story.append(Spacer(1, 10))

    # 8. "7. Microsoft 365 configuration evidence" (AGRC-163)
    tenant_heading = Paragraph(_t("7. Microsoft 365 configuration evidence"), section_heading_style)
    tenant = view.tenant_evidence
    if tenant is None:
        story.append(
            KeepTogether(
                [
                    tenant_heading,
                    Paragraph(_t("No Microsoft 365 configuration has been collected."), italic_style),
                ]
            )
        )
    else:
        tenant_name = f"{tenant.tenant_name}, " if tenant.tenant_name else ""
        tenant_intro = Paragraph(
            _escape(
                _t(
                    "Snapshot of {tenant}collected {when} from {source}. These results are evidence for "
                    "the listed subcategories; they do not set the control status.",
                    tenant=tenant_name,
                    when=_fmt_timestamp(tenant.collected_at),
                    source=_t(tenant.source_label),
                )
            ),
            body_style,
        )
        tenant_data = [
            [
                Paragraph(_t("Control"), table_header_style),
                Paragraph(_t("Check"), table_header_style),
                Paragraph(_t("Result"), table_header_style),
                Paragraph(_t("Finding"), table_header_style),
            ]
        ]
        for check in tenant.checks:
            tenant_data.append(
                [
                    Paragraph(_escape(check.control_code), table_cell_bold),
                    Paragraph(_escape(_t(check.title)), table_cell_style),
                    Paragraph(_escape(_t(check.outcome_label)), table_cell_style),
                    Paragraph(_escape(check.summary), table_cell_style),
                ]
            )
        tenant_table = Table(
            tenant_data,
            colWidths=[2.2 * cm, 4.0 * cm, 3.2 * cm, 7.6 * cm],
            repeatRows=1,
        )
        tenant_table.setStyle(grid_table_style)
        # The heading and introduction move to the next page with the table instead of being left alone.
        story.append(KeepTogether([tenant_heading, tenant_intro, tenant_table]))
        for check in tenant.checks:
            for setting in check.settings:
                setting_text = (
                    f"{_escape(check.control_code)}: {_escape(setting.reference)}"
                )
                if setting.excerpt:
                    setting_text += f" — <i>{_escape(setting.excerpt)}</i>"
                story.append(Paragraph(setting_text, body_style))

    story.extend(
        _maturity_story(
            view,
            section_heading_style,
            body_style,
            italic_style,
            table_cell_style,
            table_cell_bold,
            table_header_style,
            grid_table_style,
        )
    )

    if gap_list is not None:
        story.append(Paragraph(_t("9. Gaps, risks and remediation"), section_heading_style))
        if gap_list.rules_provisional or gap_list.remediation_rules_provisional:
            story.append(
                Paragraph(
                    _t(
                        "Priorities, risk classifications and remediation templates are provisional "
                        "until Aligo confirms them. Recommendations require consultant review."
                    ),
                    italic_style,
                )
            )
        if any(gap.priority_review is not None for gap in gap_list.gaps):
            story.append(
                Paragraph(
                    _t(
                        "A consultant reviewed the priority of the gaps marked below for this assessment; "
                        "the other priorities are still provisional."
                    ),
                    italic_style,
                )
            )
        if not gap_list.gaps:
            story.append(Paragraph(_t("No reviewed gaps are available."), body_style))
        for gap in gap_list.gaps:
            risks = (
                "; ".join(
                    f"{_t(risk.name)} ({_t(risk.severity) if risk.severity else _t('severity pending')})"
                    for risk in gap.risks
                )
                or _t("Not classified")
            )
            gap_heading = [
                Paragraph(
                    f"<b>{_escape(gap.control_code)} — {_escape(gap.control_title)}</b> "
                    f"({_escape(_t(gap.status_label))})",
                    body_style,
                ),
                Paragraph(
                    _t(
                        "Priority: {priority}. Risks: {risks}.",
                        priority=_escape(_t(gap.priority) if gap.priority else _t("Not classified")),
                        risks=_escape(risks),
                    ),
                    body_style,
                ),
            ]
            if gap.reason:
                gap_heading.append(
                    Paragraph(_t("Priority rationale: {reason}", reason=_escape(translate_text(gap.reason))), body_style)
                )
            # A changed priority's reason is already in the rationale above (AGRC-276).
            review = gap.priority_review
            if review is not None and review.action == "confirmed":
                gap_heading.append(
                    Paragraph(_t("Priority confirmed by a consultant for this assessment."), body_style)
                )
            story.append(KeepTogether(gap_heading))
            if gap.remediation is None:
                story.append(
                    Paragraph(_t("Remediation: needs human review."), italic_style)
                )
            else:
                remedy = gap.remediation
                story.append(
                    Paragraph(_t("Recommendation: {task}", task=_escape(_t(remedy.task))), body_style)
                )
                story.append(
                    Paragraph(
                        _t("What to do: {description}", description=_escape(_t(remedy.task_description))),
                        body_style,
                    )
                )
                for index, step in enumerate(remedy.how_to, 1):
                    story.append(Paragraph(f"{index}. {_escape(_t(step))}", body_style))
                story.append(
                    Paragraph(
                        _t(
                            "Evidence to close: {evidence}. Basis: reviewed result version {version} ({basis}).",
                            evidence=_escape("; ".join(_t(item) for item in remedy.evidence_to_close)),
                            version=gap.result_version,
                            basis=_escape(_t(gap.basis.replace("_", " "))),
                        ),
                        body_style,
                    )
                )
        if gap_list.gaps:
            story.extend(
                _risk_plan_story(
                    build_remediation_by_risk(gap_list, view.assessment.kb_version),
                    body_style,
                    italic_style,
                    table_cell_style,
                    table_cell_bold,
                    table_header_style,
                    grid_table_style,
                )
            )
            story.extend(
                _roadmap_story(
                    build_roadmap(gap_list),
                    body_style,
                    italic_style,
                    table_cell_style,
                    table_cell_bold,
                    table_header_style,
                    grid_table_style,
                )
            )

    if comparison is not None:
        story.extend(
            _comparison_story(
                comparison,
                10 if gap_list is not None else 9,
                section_heading_style,
                body_style,
                italic_style,
                notice_style,
                table_cell_style,
                table_cell_bold,
                table_header_style,
                grid_table_style,
                kv_table_style,
            )
        )

    page_callback = _make_page_callback(view)
    doc.build(story, onFirstPage=page_callback, onLaterPages=page_callback)

    return buffer.getvalue()


def _maturity_story(
    view: ReportView,
    section_heading_style,
    body_style,
    italic_style,
    table_cell_style,
    table_cell_bold,
    table_header_style,
    grid_table_style,
) -> list:
    """ "8. Maturity" (AGRC-193): current and target level per subcategory, labelled as provisional."""
    heading = Paragraph(_t("8. Maturity (provisional)"), section_heading_style)
    maturity = view.maturity
    if maturity is None or not maturity.controls:
        return [
            Spacer(1, 10),
            KeepTogether(
                [heading, Paragraph(_t("No subcategories in scope."), italic_style)]
            ),
        ]

    def level(value, label):
        return "—" if value is None else f"{value} {_t(label)}"

    averages = _t(
        "Assessed {assessed}; not applicable {not_applicable}; not enough information {insufficient}; "
        "pending review {pending}. ",
        assessed=maturity.assessed,
        not_applicable=maturity.not_applicable,
        insufficient=maturity.insufficient_information,
        pending=maturity.pending_review,
    )
    if maturity.average_current is not None:
        averages += _t(
            "Average current {current}, average target {target}, {below} below target.",
            current=f"{maturity.average_current:.2f}",
            target=f"{maturity.average_target:.2f}",
            below=maturity.below_target,
        )
    rows = [
        [
            Paragraph(_t("Control"), table_header_style),
            Paragraph(_t("Current"), table_header_style),
            Paragraph(_t("Target"), table_header_style),
            Paragraph(_t("Gap"), table_header_style),
            Paragraph(_t("Basis"), table_header_style),
        ]
    ]
    state_labels = {
        "not_applicable": "Not applicable",
        "insufficient_information": "Not enough information",
        "pending_review": "Pending review",
    }
    for control in maturity.controls:
        if control.state == "assessed":
            basis = _t("Consultant") if control.current_basis == "consultant" else _t("Rule (provisional)")
            if control.target_basis == "provisional_default":
                basis += _t("; default target")
            if control.requires_review:
                basis += _t("; needs review")
            cells = [
                level(control.current, control.current_label),
                level(control.target, control.target_label),
                str(control.gap),
                basis,
            ]
        else:
            cells = ["—", "—", "—", _t(state_labels[control.state])]
        rows.append(
            [Paragraph(_escape(control.code), table_cell_bold)]
            + [Paragraph(_escape(cell), table_cell_style) for cell in cells]
        )
    table = Table(
        rows, colWidths=[2.2 * cm, 3.8 * cm, 3.8 * cm, 1.4 * cm, 5.8 * cm], repeatRows=1
    )
    table.setStyle(grid_table_style)
    story = [
        Spacer(1, 10),
        KeepTogether(
            [
                heading,
                Paragraph(_escape(_t(maturity.disclaimer)), italic_style),
                Paragraph(_escape(averages), body_style),
            ]
        ),
    ]
    if maturity.by_function:
        story.append(
            KeepTogether(
                _function_posture(
                    maturity.by_function,
                    body_style,
                    table_cell_style,
                    table_cell_bold,
                    table_header_style,
                    grid_table_style,
                )
            )
        )
    story.append(table)
    return story


FUNCTION_NAMES = {
    "GV": "Govern",
    "ID": "Identify",
    "PR": "Protect",
    "DE": "Detect",
    "RS": "Respond",
    "RC": "Recover",
}


def _function_chart(by_function) -> Drawing:
    """AGRC-271: average current vs target maturity per CSF function, from the table's numbers."""
    drawing = Drawing(17 * cm, 5.2 * cm)
    chart = VerticalBarChart()
    chart.x, chart.y = 1.2 * cm, 0.9 * cm
    chart.width, chart.height = 12.5 * cm, 3.9 * cm
    chart.data = [
        [row.average_current or 0 for row in by_function],
        [row.average_target or 0 for row in by_function],
    ]
    chart.categoryAxis.categoryNames = [_t(FUNCTION_NAMES.get(row.function, row.function)) for row in by_function]
    chart.categoryAxis.labels.fontSize = 7
    chart.valueAxis.valueMin, chart.valueAxis.valueMax, chart.valueAxis.valueStep = 0, 5, 1
    chart.valueAxis.labels.fontSize = 7
    chart.barSpacing = 1
    chart.groupSpacing = 8
    chart.bars[0].fillColor = colors.HexColor("#2f6f8f")
    chart.bars[1].fillColor = colors.HexColor("#c9d6df")
    drawing.add(chart)
    legend = Legend()
    legend.x, legend.y = 14.2 * cm, 4.4 * cm
    legend.fontSize = 7
    legend.alignment = "right"
    legend.colorNamePairs = [
        (colors.HexColor("#2f6f8f"), _t("Average current")),
        (colors.HexColor("#c9d6df"), _t("Average target")),
    ]
    drawing.add(legend)
    return drawing


def _function_posture(
    by_function, body_style, table_cell_style, table_cell_bold, table_header_style, grid_table_style
) -> list:
    rows = [
        [
            Paragraph(_t("Function"), table_header_style),
            Paragraph(_t("Assessed"), table_header_style),
            Paragraph(_t("Average current"), table_header_style),
            Paragraph(_t("Average target"), table_header_style),
            Paragraph(_t("Below target"), table_header_style),
        ]
    ]
    for row in by_function:
        rows.append(
            [
                Paragraph(_escape(_t(FUNCTION_NAMES.get(row.function, row.function))), table_cell_bold),
                Paragraph(str(row.assessed), table_cell_style),
                Paragraph("—" if row.average_current is None else f"{row.average_current:.2f}", table_cell_style),
                Paragraph("—" if row.average_target is None else f"{row.average_target:.2f}", table_cell_style),
                Paragraph(str(row.below_target), table_cell_style),
            ]
        )
    table = Table(rows, colWidths=[3.4 * cm, 2.4 * cm, 3.6 * cm, 3.6 * cm, 4.0 * cm])
    table.setStyle(grid_table_style)
    return [
        Paragraph(_t("<b>Posture by CSF function</b> (provisional, not a NIST rating)"), body_style),
        _function_chart(by_function),
        table,
        Spacer(1, 6),
    ]


def _risk_plan_story(
    plan: RemediationByRisk,
    body_style,
    italic_style,
    table_cell_style,
    table_cell_bold,
    table_header_style,
    grid_table_style,
) -> list:
    """AGRC-281: the recommendations grouped by risk level, with the risks each one mitigates."""
    if not plan.levels:
        return []
    rows = [
        [
            Paragraph(_t("Risk level"), table_header_style),
            Paragraph(_t("Control"), table_header_style),
            Paragraph(_t("Recommendation"), table_header_style),
            Paragraph(_t("Mitigates"), table_header_style),
        ]
    ]
    for group in plan.levels:
        for index, item in enumerate(group.recommendations):
            categories = "; ".join(
                f"{_t(risk.name)} ({_t(risk.severity) if risk.severity else _t('severity pending')})"
                for risk in item.mitigates
            ) or _t(NO_RISK_NAMED)
            recommendation = _escape(translate_text(item.task))
            if item.also_relevant_to:
                recommendation += (
                    "<br/><i>"
                    + _escape(_t("Cross-cutting: also relevant to {codes}", codes=", ".join(item.also_relevant_to)))
                    + "</i>"
                )
            rows.append(
                [
                    Paragraph(_escape(_t(group.label)) if index == 0 else "", table_cell_bold),
                    Paragraph(_escape(item.control_code), table_cell_bold),
                    Paragraph(recommendation, table_cell_style),
                    Paragraph(
                        f"{_escape(translate_text(item.specific_risk))}<br/><i>{_escape(categories)}</i>",
                        table_cell_style,
                    ),
                ]
            )
    table = Table(rows, colWidths=[2.6 * cm, 2.0 * cm, 7.6 * cm, 4.8 * cm], repeatRows=1)
    table.setStyle(grid_table_style)
    notes = [
        _t(
            "Each recommendation is listed under the most severe risk of its gap. Mitigates: the specific "
            "risk of the gap, then the risk categories from Aligo's list that decide the level. "
            "Cross-cutting: its knowledge-base question also maps to another gap of this assessment "
            "(provisional mappings)."
        )
    ]
    if plan.without_recommendation:
        notes.append(
            _t(
                "Without a recommendation (a consultant decides): {codes}.",
                codes=", ".join(plan.without_recommendation),
            )
        )
    return [
        Spacer(1, 8),
        KeepTogether(
            [
                Paragraph(f"<b>{_t('Recommendations by risk level')}</b>", body_style),
                Paragraph(_escape(" ".join(notes)), italic_style),
                table,
            ]
        ),
    ]


def _roadmap_story(
    roadmap: RemediationRoadmap,
    body_style,
    italic_style,
    table_cell_style,
    table_cell_bold,
    table_header_style,
    grid_table_style,
) -> list:
    """AGRC-274: the remediation roadmap, in the same order as the CSV export."""
    rows = [
        [
            Paragraph(_t("#"), table_header_style),
            Paragraph(_t("Phase"), table_header_style),
            Paragraph(_t("Control"), table_header_style),
            Paragraph(_t("Priority"), table_header_style),
            Paragraph(_t("Effort"), table_header_style),
            Paragraph(_t("Action"), table_header_style),
        ]
    ]
    for action in roadmap.actions:
        rows.append(
            [
                Paragraph(str(action.order), table_cell_style),
                Paragraph(_escape(_t(action.phase_label)), table_cell_style),
                Paragraph(_escape(action.control_code), table_cell_bold),
                Paragraph(_escape(_t(action.priority) if action.priority else _t("Not classified")), table_cell_style),
                Paragraph(_escape(_t(action.effort) if action.effort else "—"), table_cell_style),
                Paragraph(_escape(_t(action.action)), table_cell_style),
            ]
        )
    table = Table(
        rows, colWidths=[0.8 * cm, 2.6 * cm, 2.0 * cm, 1.8 * cm, 1.6 * cm, 8.2 * cm], repeatRows=1
    )
    table.setStyle(grid_table_style)
    summary = _t(
        "{quick} quick win(s), {strategic} strategic action(s), {decision} needing a consultant decision.",
        quick=roadmap.quick_wins,
        strategic=roadmap.strategic,
        decision=roadmap.needs_decision,
    )
    return [
        Spacer(1, 8),
        KeepTogether(
            [
                Paragraph(_t("<b>Remediation roadmap</b>"), body_style),
                Paragraph(
                    _t(
                        "Quick wins (Critical or High priority, short term) first, then strategic "
                        "actions. Phases and effort are provisional estimates from the remediation "
                        "templates ({rules}); owner and due date are not set yet.",
                        rules=_escape(roadmap.rules_id),
                    ),
                    italic_style,
                ),
                Paragraph(_escape(summary), body_style),
            ]
        ),
        table,
    ]


def _comparison_story(
    comparison: AssessmentComparison,
    section_number: int,
    section_heading_style,
    body_style,
    italic_style,
    notice_style,
    table_cell_style,
    table_cell_bold,
    table_header_style,
    grid_table_style,
    kv_table_style,
) -> list:
    """Optional comparison section (HU-24), only when a previous assessment was selected."""
    previous = comparison.previous
    current = comparison.current
    story: list = [
        Spacer(1, 10),
        Paragraph(
            _escape(_t("{number}. Comparison with {title}", number=section_number, title=previous.title)),
            section_heading_style,
        ),
    ]
    for warning in comparison.warnings:
        story.append(Paragraph(_escape(_t(warning.message)), notice_style))

    change = comparison.compliance_change_pct
    change_text = _t("Not available") if change is None else _t("{change} percentage points", change=f"{change:+.1f}")
    previous_date = _fmt_date(previous.completed_at) if previous.completed_at else _t("Not completed")
    current_date = _fmt_date(current.completed_at) if current.completed_at else _t("Not completed")
    kv = [
        [
            Paragraph(_t("Previous assessment"), table_cell_bold),
            Paragraph(
                _escape(_t("{title} (completed {date})", title=previous.title, date=previous_date)),
                table_cell_style,
            ),
        ],
        [
            Paragraph(_t("Previous compliance"), table_cell_bold),
            Paragraph(_escape(_compliance_text(previous.compliance)), table_cell_style),
        ],
        [
            Paragraph(_t("Current compliance"), table_cell_bold),
            Paragraph(
                _escape(
                    _t("{compliance}; completed {date}", compliance=_compliance_text(current.compliance), date=current_date)
                ),
                table_cell_style,
            ),
        ],
        [
            Paragraph(_t("Change"), table_cell_bold),
            Paragraph(_escape(change_text), table_cell_bold),
        ],
        [
            Paragraph(_t("Controls compared"), table_cell_bold),
            Paragraph(
                _escape(
                    _t(
                        "{common} in both assessments, {changed} changed status",
                        common=comparison.scope.common,
                        changed=comparison.changed_controls,
                    )
                ),
                table_cell_style,
            ),
        ],
    ]
    kv_table = Table(kv, colWidths=[7.0 * cm, 10.0 * cm])
    kv_table.setStyle(kv_table_style)
    story.append(kv_table)
    story.append(Spacer(1, 8))

    changed = [item for item in comparison.controls if item.change != "unchanged"]
    if not changed:
        story.append(Paragraph(_t("No compared control changed status."), italic_style))
    else:
        rows = [
            [
                Paragraph(_t("Control"), table_header_style),
                Paragraph(_t("Name"), table_header_style),
                Paragraph(_t("Previous"), table_header_style),
                Paragraph(_t("Current"), table_header_style),
                Paragraph(_t("Change"), table_header_style),
            ]
        ]
        for item in changed:
            rows.append(
                [
                    Paragraph(_escape(item.code), table_cell_bold),
                    Paragraph(_escape(item.title), table_cell_style),
                    Paragraph(
                        _escape(_status_text(item.previous_status)), table_cell_style
                    ),
                    Paragraph(
                        _escape(_status_text(item.current_status)), table_cell_style
                    ),
                    Paragraph(_escape(_t(CHANGE_LABELS[item.change])), table_cell_style),
                ]
            )
        table = Table(
            rows,
            colWidths=[2.3 * cm, 5.7 * cm, 3.2 * cm, 3.2 * cm, 2.6 * cm],
            repeatRows=1,
        )
        table.setStyle(grid_table_style)
        story.append(table)

    if comparison.scope.added or comparison.scope.removed:
        story.append(Spacer(1, 6))
        if comparison.scope.added:
            story.append(
                Paragraph(
                    _escape(
                        _t("Only in the current assessment: ")
                        + ", ".join(comparison.scope.added)
                    ),
                    body_style,
                )
            )
        if comparison.scope.removed:
            story.append(
                Paragraph(
                    _escape(
                        _t("Only in the previous assessment: ")
                        + ", ".join(comparison.scope.removed)
                    ),
                    body_style,
                )
            )
    return story
