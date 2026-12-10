"""AGRC-274: remediation roadmap from the reviewed gap list, and its CSV export."""

import csv
import io

from app.schemas.gaps import GapList
from app.services.gaps import build_gap_list
from app.services.roadmap import CSV_COLUMNS, NO_RECOMMENDATION, build_roadmap, roadmap_csv
from tests.test_gaps import NOW, consultant_version, report_input


def gap_list() -> GapList:
    return build_gap_list(
        report_input(
            **{
                "GV.PO-02": [consultant_version("not_implemented")],  # Medium, short term
                "PR.AA-05": [consultant_version("not_implemented")],  # High, mid term
                "RC.RP-01": [consultant_version("not_implemented")],  # no rule, no template
                "PR.AA-03": [consultant_version("partially_implemented")],  # High, short term
                "PR.DS-11": [consultant_version("not_implemented")],  # Critical, short term
                "PR.AA-01": [consultant_version("implemented")],  # not a gap
            }
        ),
        NOW,
    )


def parse(text):
    assert text.startswith("﻿")
    return list(csv.reader(io.StringIO(text[1:])))


def test_quick_wins_come_first_then_strategic_then_decisions():
    gaps = gap_list()
    roadmap = build_roadmap(gaps)

    phases = {action.control_code: action.phase for action in roadmap.actions}
    assert phases == {
        "PR.DS-11": "quick_win",
        "PR.AA-03": "quick_win",
        "PR.AA-05": "strategic",
        "GV.PO-02": "strategic",
        "RC.RP-01": "needs_decision",
    }
    assert [action.order for action in roadmap.actions] == [1, 2, 3, 4, 5]
    assert (roadmap.quick_wins, roadmap.strategic, roadmap.needs_decision) == (2, 2, 1)

    # Within a phase the gap list order (most critical first) is kept.
    gap_order = [gap.control_code for gap in gaps.gaps]
    for phase in ("quick_win", "strategic"):
        in_phase = [action.control_code for action in roadmap.actions if action.phase == phase]
        assert in_phase == [code for code in gap_order if code in in_phase]


def test_effort_comes_from_the_time_horizon_and_nothing_is_invented():
    actions = {action.control_code: action for action in build_roadmap(gap_list()).actions}

    assert (actions["PR.DS-11"].effort, actions["PR.DS-11"].time_horizon) == ("Low", "Short term")
    assert (actions["PR.AA-05"].effort, actions["PR.AA-05"].time_horizon) == ("Medium", "Mid term")
    undecided = actions["RC.RP-01"]
    assert (undecided.priority, undecided.effort, undecided.dependency) == (None, None, None)
    assert undecided.action == NO_RECOMMENDATION
    assert all(action.owner is None and action.due_date is None for action in actions.values())


def test_the_roadmap_is_provisional():
    roadmap = build_roadmap(gap_list())
    assert roadmap.provisional is True
    assert roadmap.rules_id == "rule:roadmap-0.1"


def test_no_gaps_means_an_empty_roadmap():
    roadmap = build_roadmap(build_gap_list(report_input(**{"PR.AA-01": [consultant_version("implemented")]}), NOW))
    assert roadmap.actions == []
    assert parse(roadmap_csv(roadmap)) == [list(CSV_COLUMNS)]


def test_csv_lists_the_same_actions_in_the_same_order():
    roadmap = build_roadmap(gap_list())
    header, *rows = parse(roadmap_csv(roadmap))

    assert header == list(CSV_COLUMNS)
    assert [row[2] for row in rows] == [action.control_code for action in roadmap.actions]
    first = dict(zip(header, rows[0]))
    assert first["order"] == "1"
    assert first["phase"] == "Quick win"
    assert first["effort"] == "Low"
    assert first["owner"] == "" and first["due_date"] == ""
    assert first["provisional"] == "yes"
    assert dict(zip(header, rows[-1]))["priority"] == "Not classified"


def test_csv_cells_never_run_as_formulas():
    roadmap = build_roadmap(gap_list())
    roadmap.actions[0].control_title = "=HYPERLINK(\"http://example.com\")"
    roadmap.actions[1].action = "+1 then -2 @home"

    _, *rows = parse(roadmap_csv(roadmap))

    assert rows[0][3].startswith("'=")
    assert rows[1][9].startswith("'+")


def test_the_pdf_shows_the_roadmap_in_csv_order():
    from io import BytesIO

    import pdfplumber

    from app.services.reports.pdf import render_report_pdf
    from app.services.reports.builder import build_report_view

    data = report_input(
        **{
            "GV.PO-02": [consultant_version("not_implemented")],
            "PR.DS-11": [consultant_version("not_implemented")],
        }
    )
    view = build_report_view(data, NOW)
    gaps = build_gap_list(data, NOW, view=view)

    with pdfplumber.open(BytesIO(render_report_pdf(view, gap_list=gaps))) as pdf:
        text = " ".join(" ".join(page.extract_text() or "" for page in pdf.pages).split())

    roadmap_text = text[text.index("Remediation roadmap"):]
    assert "1 quick win(s), 1 strategic action(s), 0 needing a consultant decision." in roadmap_text
    assert roadmap_text.index("PR.DS-11") < roadmap_text.index("GV.PO-02")
