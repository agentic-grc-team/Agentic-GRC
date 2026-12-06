"""Passage matching of document text to controls (HU-12). Pure unit tests, no database."""

import tempfile
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from app.api.v1.endpoints.evidence import extract_text
from app.services.assessment_scope import CONTROLS_AWAITING_TERMS, KB_SCOPES
from app.services.knowledge_bases import load_knowledge_base
from app.services.passage_matching import (
    CONTROL_TERMS,
    EXCERPT_MAX_CHARS,
    MAX_CONFIDENCE,
    MAX_MATCHES_PER_FILE_AND_CONTROL,
    MIN_MATCH_CONFIDENCE,
    fold,
    match_text,
    split_passages,
)

DEMO_CONTROLS = ["PR.AA-01", "PR.AA-03", "PR.AA-05"]


def matches_for(text, code):
    return [match for match in match_text(text, DEMO_CONTROLS) if match.control_code == code]


# --- The term lists ------------------------------------------------------------------------


def test_every_control_in_the_kb_scope_has_terms_or_is_awaiting_them():
    in_scope = {code for codes in KB_SCOPES.values() for code in codes}

    assert set(CONTROL_TERMS) | CONTROLS_AWAITING_TERMS == in_scope
    # A control that gets terms must leave the awaiting list.
    assert not set(CONTROL_TERMS) & CONTROLS_AWAITING_TERMS


def test_terms_are_written_folded_and_core_terms_exist():
    for code, terms in CONTROL_TERMS.items():
        assert terms.core, code
        for term in terms.core + terms.supporting:
            assert term == fold(term), (code, term)
            assert term == " ".join(term.split()), (code, term)
        assert not set(terms.core) & set(terms.supporting), code
        for term in terms.context:
            assert term == fold(term) and term == " ".join(term.split()), (code, term)


# --- Matching ------------------------------------------------------------------------------


def test_an_english_mfa_passage_matches_pr_aa_03_with_its_terms():
    text = "All administrator accounts must use MFA with an authenticator app when they sign in."

    [match] = matches_for(text, "PR.AA-03")

    assert match.matched_terms == ("mfa", "administrator", "authenticator")
    assert match.confidence == 0.75
    assert match.excerpt == text


def test_a_spanish_passage_with_accents_matches():
    text = "Todas las cuentas de administrador deben usar autenticación multifactor."

    [match] = matches_for(text, "PR.AA-03")

    assert match.matched_terms == ("autenticacion multifactor", "administrador")
    assert match.excerpt == text  # the excerpt keeps the original text, accents included


def test_unrelated_text_gives_no_match():
    text = "The cafeteria opens at eight. Visitors sign the guest book at reception."

    assert match_text(text, DEMO_CONTROLS) == []


def test_supporting_terms_alone_are_not_a_match():
    text = "Every employee and contractor reports to human resources on the last working day."

    assert matches_for(text, "PR.AA-01") == []


def test_terms_match_whole_words_only():
    # "hr" inside "three" and "mfa" inside "comfortable" must not count.
    text = "Three comfortable chairs. Offboarding is handled by the service desk."

    [match] = matches_for(text, "PR.AA-01")

    assert match.matched_terms == ("offboarding",)


def test_plural_and_hyphenated_forms_match():
    text = "Leavers are removed by the service desk. Multi-factor authentication is mandatory."

    assert matches_for(text, "PR.AA-01")[0].matched_terms[0] == "leaver"
    assert matches_for(text, "PR.AA-03")[0].matched_terms[0] == "multi factor authentication"


def test_confidence_grows_with_terms_and_is_capped():
    one_term = "Offboarding is documented."
    many_terms = (
        "Offboarding: human resources notifies IT on the last working day, and the employee or "
        "contractor has their account deprovisioned within 24 hours; access revocation is logged."
    )

    assert matches_for(one_term, "PR.AA-01")[0].confidence == MIN_MATCH_CONFIDENCE
    assert matches_for(many_terms, "PR.AA-01")[0].confidence == MAX_CONFIDENCE


def test_the_same_text_always_gives_the_same_matches():
    text = "Access rights are subject to a quarterly access review.\n\nMFA is required for admins."

    assert match_text(text, DEMO_CONTROLS) == match_text(text, DEMO_CONTROLS)


def test_controls_without_terms_are_skipped():
    # No knowledge base has GV.OC-01 in scope, so it has no terms.
    assert match_text("MFA is required for every login.", ["GV.OC-01"]) == []


def test_at_most_a_few_passages_per_control():
    text = "\n\n".join(f"Paragraph {number}: MFA is required." for number in range(6))

    assert len(matches_for(text, "PR.AA-03")) == MAX_MATCHES_PER_FILE_AND_CONTROL


# --- Locator and excerpt -------------------------------------------------------------------


def test_the_locator_points_at_the_passage_in_the_extracted_text():
    text = "Introduction to the policy.\n\nOffboarding: accounts are disabled on the last day.\n\nEnd."

    [match] = matches_for(text, "PR.AA-01")

    passage = match.passage
    assert text[passage.char_start:passage.char_end] == "Offboarding: accounts are disabled on the last day."
    assert passage.page is None  # no page breaks in this text


def test_page_breaks_give_the_page_number():
    text = "Cover page\fSecond page about something else.\fThird page: MFA is required for admins."

    [match] = matches_for(text, "PR.AA-03")

    assert match.passage.page == 3


def test_a_heading_becomes_the_section_and_its_terms_count():
    text = "3.2 Access Review\nAll access rights are checked every quarter by the system owner."

    [match] = matches_for(text, "PR.AA-05")

    assert match.passage.section == "3.2 Access Review"
    assert "access review" in match.matched_terms
    assert match.excerpt == "All access rights are checked every quarter by the system owner."


def test_a_heading_alone_never_makes_a_match():
    # Reported in review of #81: a date under an "MFA" heading was shown as MFA evidence.
    text = "4. MFA\nVerification date: 2026-11-06\n\nAll other text here about nothing."

    assert matches_for(text, "PR.AA-03") == []


def test_a_heading_term_counts_only_with_a_term_of_the_passage_itself():
    with_term = "4. MFA\nAll administrator accounts are covered."
    without_term = "4. MFA\nAll other text here about nothing."

    [match] = matches_for(with_term, "PR.AA-03")
    assert match.matched_terms == ("mfa", "administrator")
    assert matches_for(without_term, "PR.AA-03") == []


def test_a_title_case_sentence_is_part_of_the_passage_not_a_heading():
    # Reported in review of #81: this sentence became the section and never appeared in an excerpt.
    text = "MFA Is Required For Admins\nAll other text here about nothing."

    [match] = matches_for(text, "PR.AA-03")

    assert match.passage.section is None
    assert match.excerpt.startswith("MFA Is Required For Admins")


def test_a_long_passage_gives_a_short_excerpt_around_the_first_core_term():
    filler = "This sentence describes general security governance in some detail. " * 8
    text = filler + "Administrators must use multi-factor authentication for every remote login. " + filler

    [match] = matches_for(text, "PR.AA-03")

    assert len(match.excerpt) <= EXCERPT_MAX_CHARS
    assert "multi-factor authentication" in match.excerpt
    assert match.excerpt.split()[0] in filler.split() + ["Administrators"]  # starts at a word


def test_passages_split_at_blank_lines_and_keep_wrapped_lines_together():
    text = "First line of a paragraph\nthat wraps onto a second line.\n\nA second paragraph."

    passages = split_passages(text)

    assert [passage.text for passage in passages] == [
        "First line of a paragraph\nthat wraps onto a second line.",
        "A second paragraph.",
    ]


# --- Page breaks in uploaded PDFs ----------------------------------------------------------


def test_pdf_extraction_keeps_pages_apart():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "policy.pdf"
        document = canvas.Canvas(str(path))
        document.drawString(72, 720, "Cover page")
        document.showPage()
        document.drawString(72, 720, "MFA is required for all administrator accounts.")
        document.showPage()
        document.save()

        text = extract_text(str(path), ".pdf")

    assert text.split("\f") == ["Cover page", "MFA is required for all administrator accounts."]
    assert matches_for(text, "PR.AA-03")[0].passage.page == 2


# --- The controls csf-0.3 adds (lexical-0.3) -------------------------------------------------

CSF_0_3_CONTROLS = list(KB_SCOPES["csf-0.3"])
NEW_CONTROLS = sorted(set(KB_SCOPES["csf-0.3"]) - set(KB_SCOPES["demo-0.2"]))

# One English passage per new control, with every control it must match among all of csf-0.3.
# The Spanish passages are in evals/passage_cases_es.yaml (tests/test_spanish_documents.py).
ENGLISH_PASSAGES = {
    "ID.AM-01": ("IT keeps a hardware inventory of every laptop and server, with its owner and serial number.", []),
    "ID.AM-02": ("The software inventory lists every SaaS subscription with its owner and license.", []),
    "ID.AM-05": ("The business impact analysis gives each system a criticality rating.", []),
    "ID.AM-07": ("The data inventory records where customer data is stored and who the data owner is.", []),
    "PR.AA-02": ("Shared accounts are not allowed: every person signs in with an individual account.", []),
    "PR.DS-01": (
        "Laptops use full disk encryption with BitLocker, so data cannot be read if a device is lost or stolen.",
        [],
    ),
    "PR.DS-02": ("Email with external parties is sent over enforced TLS.", []),
    "PR.DS-11": ("Backups run daily and one immutable copy is kept offline.", []),
    "DE.CM-01": ("Intrusion detection alerts from the firewall are reviewed every morning.", []),
    "DE.CM-03": ("The unified audit log is turned on and risky sign-ins raise an alert.", []),
    "DE.CM-09": ("Every computer runs endpoint protection with EDR, and its alerts are triaged the same day.", []),
    "GV.PO-01": (
        "The information security policy is approved by senior management and every employee must "
        "acknowledge the policy.",
        [],
    ),
    "GV.PO-02": ("This information security policy will be reviewed at least once a year and after new regulations.", []),
    "RS.MA-02": ("Staff report security incidents to the service desk, which records each incident ticket.", []),
    "RS.MA-03": ("The security incident severity matrix sets critical, high, medium and low priorities.", []),
    "RS.MA-04": ("The escalation matrix says which security incidents are escalated to management within two hours.", []),
    "RS.MA-05": (
        "The incident response lead applies the recovery criteria before moving from containment to recovery.",
        [],
    ),
    "RC.RP-02": ("The disaster recovery plan sets the recovery priorities and the RTO of each critical system.", []),
    "RC.RP-05": ("Restored systems are scanned for malware before the return to normal operation is confirmed.", []),
}

# English text that uses a word of a new control in another sense, and must match nothing.
ENGLISH_TRAPS = [
    "Security penetration tests look for privilege escalation paths.",
    "The holiday form is at https://intranet.example.com/holidays.",
    "Do not forward company email to a personal account.",
    "High severity vulnerabilities are fixed within thirty days.",
    "All staff take phishing awareness training every year.",
    "The project has the backing of the board.",
    "Remote staff connect through the VPN.",
    "The information security risk register is reviewed and updated every year.",
    # "Monitoring service" alone is uptime monitoring too; only a security monitoring service is core.
    "The provider's monitoring service checks uptime every minute.",
    # The same practice outside IT and security (#121 review): HR, finance, customer service,
    # facilities and occupational safety. evals/passage_cases_es.yaml has the Spanish ones.
    "The travel policy was approved by management and is published on the intranet.",
    "Customer complaints are escalated to the service manager within 24 hours.",
    "Support tickets go through triage by the help desk every morning.",
    "The vacation policy was approved by management and is communicated to all staff during onboarding.",
    "The travel expenses policy is reviewed annually with the finance team.",
    "The fixed asset inventory is reconciled with accounting every year, and each asset has an owner.",
    "The maintenance manager keeps the equipment inventory of the air conditioners with their serial numbers.",
    "If the customer is not satisfied, the advisor must escalate to the sales manager within 24 hours.",
    "Expenses over one million pesos must be reported to management.",
    "Each manager names a backup who approves the weekly requests during their holidays.",
    "Every workplace accident or incident is recorded in the incident report and sent to the insurer.",
    "Patient triage in the emergency room is done by the nursing staff.",
    "The debt recovery plan prioritises customers more than 90 days overdue.",
    "Starting the recovery of overdue receivables is the collections team's job.",
    "User activity in the mobile app is measured with Google Analytics.",
    "The occupational health and safety policy was approved by management.",
    "Customer service incidents are classified by severity and impact.",
    "After the refurbishment, the return to normal operation of the office is confirmed by the facilities manager.",
    # Second review of #121: a context word in another sense in the same sentence ("HR system",
    # "security guard").
    "Each manager names a backup who approves weekly requests in the HR system.",
    "The security guard must escalate to management within 24 hours.",
]


def matched_codes(text):
    return sorted({match.control_code for match in match_text(text, CSF_0_3_CONTROLS)})


def test_every_new_control_has_an_english_passage():
    assert sorted(ENGLISH_PASSAGES) == NEW_CONTROLS


@pytest.mark.parametrize("code", sorted(ENGLISH_PASSAGES))
def test_an_english_passage_matches_exactly_its_control(code):
    text, also = ENGLISH_PASSAGES[code]

    assert matched_codes(text) == sorted([code, *also])


@pytest.mark.parametrize("text", ENGLISH_TRAPS)
def test_a_word_used_in_another_sense_matches_nothing(text):
    assert matched_codes(text) == []


def test_an_mfa_sign_in_is_not_taken_as_sign_in_monitoring():
    # "Sign-in" and "Microsoft 365" are only supporting terms of DE.CM-03: an MFA policy names them.
    assert matched_codes("Every sign-in to Microsoft 365 requires MFA.") == ["PR.AA-03"]
    assert matched_codes("Inicio de sesión en el directorio activo con doble factor.") == ["PR.AA-03"]


@pytest.mark.parametrize(
    "text",
    [
        "A security operations center handles the alerts 24/7, weekends included.",
        "MDR is provided around the clock.",
        "A managed detection and response provider watches the environment.",
        "We have 24/7 monitoring, weekends included.",
        "Un centro de operaciones de seguridad atiende las alertas.",
        "Contamos con un servicio de monitoreo de seguridad.",
        "El proveedor hace monitoreo 24/7.",
    ],
)
def test_round_the_clock_monitoring_matches_the_three_monitoring_controls(text):
    # Question LOG-02 maps to DE.CM-01, DE.CM-03 and DE.CM-09, so every round-the-clock
    # monitoring service matches all three.
    assert matched_codes(text) == ["DE.CM-01", "DE.CM-03", "DE.CM-09"]


def test_a_generic_asset_inventory_matches_hardware_and_software():
    # Question AST-03 maps to ID.AM-01 and ID.AM-02.
    assert matched_codes("The IT asset inventory is updated every month.") == ["ID.AM-01", "ID.AM-02"]
    assert matched_codes("Servers and applications are recorded in the CMDB.") == ["ID.AM-01", "ID.AM-02"]
    # Written out, a CMDB is IT by itself and needs no other context word.
    assert matched_codes("The configuration management database is updated every month.") == ["ID.AM-01", "ID.AM-02"]


@pytest.mark.parametrize(
    "text",
    [
        "Backups of all systems run nightly.",
        "A backup of every system is taken each night.",
        "We back up all servers every night.",
        "The ERP database is backed up daily.",
        "The daily backup of the file server is kept for 30 days.",
        "El backup de los sistemas se hace cada noche.",
        "Los backups se guardan en la nube.",
    ],
)
def test_a_backup_of_data_still_matches(text):
    # "Backup" alone is also a person (ENGLISH_TRAPS); the copy of systems and data still matches.
    assert matched_codes(text) == ["PR.DS-11"]


@pytest.mark.parametrize(
    "text",
    [
        "Security incidents are escalated to management within two hours.",
        "If a security breach occurs, escalate to the CISO.",
        "Phishing reports are escalated to the security team.",
    ],
)
def test_escalation_in_a_security_text_still_matches(text):
    # "Security" alone is also physical security (ENGLISH_TRAPS); security incidents still match.
    assert matched_codes(text) == ["RS.MA-04"]


def test_a_restored_system_checked_for_malware_is_not_endpoint_protection():
    text = "Antes del retorno a la operación normal se verifica que el sistema restaurado esté libre de software malicioso."

    [match] = match_text(text, CSF_0_3_CONTROLS)

    assert match.control_code == "RC.RP-05"
    assert match.matched_terms == ("sistema restaurado", "retorno a la operacion normal", "software malicioso")
    assert match.confidence == 0.75


def test_the_evidence_examples_of_each_question_find_its_controls():
    """The terms recognise the evidence the knowledge base itself asks for.

    Every question that maps to a new control has an evidence example that matches one of the
    question's controls, and every new control is matched by an example of one of its questions.
    """
    reached = set()
    for question in load_knowledge_base("csf-0.3").questions:
        codes = {mapping.node_code for mapping in question.mappings}
        found = set()
        for example in question.evidence_examples:
            # In a document the evidence sits under a section such as "INCIDENT RESPONSE", which
            # gives the IT or security context some controls require (ControlTerms.context).
            found |= set(matched_codes(f"{question.module.upper()}\n{example}")) & codes
        if codes & set(NEW_CONTROLS):
            assert found, question.code
        reached |= found

    assert set(NEW_CONTROLS) <= reached


# --- Context words (ControlTerms.context) ----------------------------------------------------


def test_a_control_with_context_words_needs_one_in_the_passage_or_its_heading():
    plain = "El inventario de equipos se concilia cada trimestre y cada equipo tiene un responsable."

    assert matched_codes(plain) == []
    assert matched_codes(plain.replace("equipos se", "equipos de cómputo se")) == ["ID.AM-01"]
    assert matched_codes(f"INVENTARIO DE TECNOLOGÍA\n{plain}") == ["ID.AM-01"]


def test_a_security_policy_heading_gives_its_approval_passage_the_context():
    # Inside a security policy the text says "esta política", so the heading carries the context.
    approval = "Esta política fue aprobada por la Junta Directiva y se publicó en la intranet."

    assert matched_codes(approval) == []
    [match] = match_text(f"POLÍTICA DE SEGURIDAD DE LA INFORMACIÓN\n{approval}", CSF_0_3_CONTROLS)
    assert match.control_code == "GV.PO-01"
    assert match.matched_terms == ("aprobada por la junta directiva", "politica fue aprobada", "intranet")
    assert match.confidence == 0.75


def test_occupational_safety_is_not_information_security():
    # "Seguridad" alone and "política de seguridad" are also "seguridad y salud en el trabajo".
    assert matched_codes("La política de seguridad y salud en el trabajo fue aprobada por la gerencia.") == []
    assert matched_codes("Todo incidente de trabajo se registra en el reporte de incidente para la ARL.") == []
    assert matched_codes("Todo incidente de seguridad se registra en el reporte de incidente.") == ["RS.MA-02"]


def test_context_words_alone_never_make_a_match():
    assert matched_codes("Seguridad de la información, ciberseguridad, sistemas, servidores y datos.") == []
