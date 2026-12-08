"""Controls in scope of a new assessment, per knowledge-base version (AGRC-73, AGRC-172), and the
NIST CSF 2.0 functions and categories used to group them (AGRC-63).

Until the knowledge base is stored in the database (E0-03), the scope of an assessment is the set
of NIST CSF 2.0 subcategories that the questions of its knowledge-base version map to. A test checks
each scope against the mappings in the version's question file (app/services/knowledge_bases.py),
so the two cannot drift apart.
"""

from app.services.framework_catalog import csf_subcategory_titles

# Official NIST CSF 2.0 functions and categories (NIST CSWP 29, Appendix A), in framework order.
CSF_FUNCTIONS = {
    "GV": "Govern",
    "ID": "Identify",
    "PR": "Protect",
    "DE": "Detect",
    "RS": "Respond",
    "RC": "Recover",
}

CSF_CATEGORIES = {
    "GV.OC": "Organizational Context",
    "GV.RM": "Risk Management Strategy",
    "GV.RR": "Roles, Responsibilities, and Authorities",
    "GV.PO": "Policy",
    "GV.OV": "Oversight",
    "GV.SC": "Cybersecurity Supply Chain Risk Management",
    "ID.AM": "Asset Management",
    "ID.RA": "Risk Assessment",
    "ID.IM": "Improvement",
    "PR.AA": "Identity Management, Authentication, and Access Control",
    "PR.AT": "Awareness and Training",
    "PR.DS": "Data Security",
    "PR.PS": "Platform Security",
    "PR.IR": "Technology Infrastructure Resilience",
    "DE.CM": "Continuous Monitoring",
    "DE.AE": "Adverse Event Analysis",
    "RS.MA": "Incident Management",
    "RS.AN": "Incident Analysis",
    "RS.CO": "Incident Response Reporting and Communication",
    "RS.MI": "Incident Mitigation",
    "RC.RP": "Incident Recovery Plan Execution",
    "RC.CO": "Incident Recovery Communication",
}

# Official NIST CSF 2.0 subcategory wording, read from the catalog file (AGRC-173), so the wording has
# one source. These titles are stored with each assessment control and end up in the report and the PDF.
CSF_SUBCATEGORY_TITLES = csf_subcategory_titles()

# Knowledge-base version -> the subcategory codes its questions map to.
# csf-0.3 is the 22-subcategory MVP scope the team proposes to Aligo (decisions form, Q1 and Q2),
# in framework order.
KB_SCOPES = {
    "demo-0.2": ("PR.AA-01", "PR.AA-03", "PR.AA-05"),
    "csf-0.3": (
        "GV.PO-01",
        "GV.PO-02",
        "ID.AM-01",
        "ID.AM-02",
        "ID.AM-05",
        "ID.AM-07",
        "PR.AA-01",
        "PR.AA-02",
        "PR.AA-03",
        "PR.AA-05",
        "PR.DS-01",
        "PR.DS-02",
        "PR.DS-11",
        "DE.CM-01",
        "DE.CM-03",
        "DE.CM-09",
        "RS.MA-02",
        "RS.MA-03",
        "RS.MA-04",
        "RS.MA-05",
        "RC.RP-02",
        "RC.RP-05",
    ),
}

# Controls that csf-0.3 adds to the demo scope.
_CSF_0_3_NEW_CONTROLS = frozenset(KB_SCOPES["csf-0.3"]) - frozenset(KB_SCOPES["demo-0.2"])

# In-scope controls that a per-control table does not cover yet. The tests that check those tables
# against KB_SCOPES accept these codes as missing and fail when a code is both covered and listed
# here, so each list can only shrink. Until then a control works in the interview and the report,
# but its gaps are unclassified and get no recommendation, or documents get no proposed passages
# for it (docs/architecture.md, section 7).
#
# Risk priority (CONTROL_RULES) and remediation (REMEDIATION_TEMPLATES): every control has them
# since AGRC-202. They stay provisional until Aligo confirms the classification rules (decisions
# form, Q3), so the list is empty but kept for the next knowledge-base version.
CONTROLS_AWAITING_RULES: frozenset[str] = frozenset()
# Passage-matching terms (CONTROL_TERMS, HU-12): every control of csf-0.3 has them since matcher
# lexical-0.3. A knowledge base that adds controls lists them here until their terms are written.
CONTROLS_AWAITING_TERMS: frozenset[str] = frozenset()


def controls_for_kb_version(kb_version: str) -> list[tuple[str, str]]:
    """(code, title) of every control in scope for this knowledge-base version."""
    return [(code, CSF_SUBCATEGORY_TITLES[code]) for code in KB_SCOPES[kb_version]]


def group_controls_by_domain(controls: list[tuple[str, str]]) -> list[dict]:
    """Group (code, title) controls into CSF functions and categories, in framework order.

    Only functions and categories that contain at least one of the given controls are returned.
    A category missing from the catalog keeps its code and gets name None, so nothing is invented.
    """
    by_category: dict[str, list[dict]] = {}
    for code, title in sorted(controls):
        by_category.setdefault(code.split("-")[0], []).append({"code": code, "title": title})

    category_order = list(CSF_CATEGORIES)
    functions = []
    for function_code, function_name in CSF_FUNCTIONS.items():
        category_codes = sorted(
            (code for code in by_category if code.startswith(f"{function_code}.")),
            key=lambda code: (
                category_order.index(code) if code in CSF_CATEGORIES else len(category_order),
                code,
            ),
        )
        if not category_codes:
            continue
        functions.append(
            {
                "code": function_code,
                "name": function_name,
                "categories": [
                    {
                        "code": category_code,
                        "name": CSF_CATEGORIES.get(category_code),
                        "controls": by_category[category_code],
                    }
                    for category_code in category_codes
                ],
            }
        )
    return functions
