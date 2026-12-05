"""Spanish documents through passage matching and HU-13 answer proposals (AGRC-234).

The matcher is checked against the labelled passages in evals/passage_cases_es.yaml; the
proposal tests use PostgreSQL, like tests/test_answer_proposals.py, and are skipped without it.
"""

from pathlib import Path

import pytest
import yaml

from app.agent.llm import FakeLLM
from app.agent.nodes import initial_state
from app.agent.schemas import DocumentAnswer, FollowUpQuestion
from app.db.models import ControlResult
from app.services.assessment_scope import KB_SCOPES
from app.services.passage_matching import match_text
from tests.agent.helpers import run_scripted
from tests.agent.test_interview_flow import I, make, make_with_documents, pytest_kb
from tests.test_answer_proposals import api, db, decide, document, generate, setup  # noqa: F401

CASES = yaml.safe_load((Path(__file__).parents[1] / "evals" / "passage_cases_es.yaml").read_text("utf-8"))["cases"]
# Every control of csf-0.3, the demo controls included: a passage must match exactly its expected
# controls among all of them, so a term that also catches another control is noticed.
CONTROLS = list(KB_SCOPES["csf-0.3"])

MFA_ES = "Todas las cuentas de administrador deben usar autenticación multifactor con Microsoft Authenticator."
REVIEW_ES = "Cada trimestre los dueños de los sistemas revisan los permisos de los usuarios y retiran los que ya no se necesitan."
POLICY_ES = f"Portada.\f1. Control de acceso\n{MFA_ES}\n\n2. Revisión de accesos\n{REVIEW_ES}"
POLICY_NAME = "política-de-accesos.pdf"


# --- The matcher on Spanish policy text ------------------------------------------------------


def matched_controls(case):
    return sorted({match.control_code for match in match_text(case["text"], CONTROLS)})


@pytest.mark.parametrize("case", [case for case in CASES if not case.get("known_miss")], ids=lambda case: case["id"])
def test_a_spanish_passage_matches_exactly_its_expected_controls(case):
    assert matched_controls(case) == sorted(case["expected"])


KNOWN_MISSES = [case for case in CASES if case.get("known_miss")]


@pytest.mark.parametrize("case", KNOWN_MISSES, ids=lambda case: case["id"])
def test_a_known_miss_never_matches_another_control(case):
    assert set(matched_controls(case)) <= set(case["expected"])


@pytest.mark.xfail(strict=True, reason="known miss: the passage names none of the control's terms")
@pytest.mark.parametrize("case", KNOWN_MISSES, ids=lambda case: case["id"])
def test_a_known_miss_is_still_missed(case):
    """Only the missing match is expected to fail, so a matcher that finds it is noticed."""
    assert set(case["expected"]) <= set(matched_controls(case))


def test_the_set_covers_every_control_and_has_passages_that_must_match_nothing():
    expected = [code for case in CASES for code in case["expected"]]

    assert set(expected) == set(CONTROLS)
    assert sum(not case["expected"] for case in CASES) >= 20


@pytest.mark.parametrize(
    ("text", "term"),
    [
        ("Sistemas debe deshabilitar las cuentas del colaborador.", "deshabilitar la cuenta"),
        ("Las cuentas privilegiadas usan autenticación multifactor.", "cuenta privilegiada"),
        ("Access reviews cover all systems.", "access review"),
    ],
)
def test_every_word_of_a_term_may_be_plural(text, term):
    """Spanish pluralises the whole phrase ("la cuenta" / "las cuentas"), not only its last word."""
    assert any(term in match.matched_terms for match in match_text(text, CONTROLS))


# --- Proposals from a Spanish document ------------------------------------------------------


def test_a_spanish_policy_gives_proposals_that_keep_its_text_and_source(api, setup, db):  # noqa: F811
    evidence = document(db, setup.organization, POLICY_ES, name=POLICY_NAME, assessment_id=setup.assessment.id)

    proposals = {proposal["control_code"]: proposal for proposal in generate(api, setup)}

    assert set(proposals) == {"PR.AA-03", "PR.AA-05"}
    mfa, review = proposals["PR.AA-03"], proposals["PR.AA-05"]
    assert mfa["excerpt"] == MFA_ES  # accents kept, never folded
    assert review["excerpt"] == REVIEW_ES
    for proposal, section in ((mfa, "1. Control de acceso"), (review, "2. Revisión de accesos")):
        start, end = proposal["locator"]["char_start"], proposal["locator"]["char_end"]
        assert POLICY_ES[start:end] == proposal["excerpt"]
        assert proposal["locator"]["section"] == section
        assert proposal["reference"] == f"document_span:{evidence.id}#page=2"
        assert proposal["file_name"] == POLICY_NAME
        assert proposal["verification"] == "not_verified"
        assert proposal["evidence_nature"] == "intent"
    # The template is English; the quote stays in the document's own words.
    assert mfa["proposed_text"] == f'Our {POLICY_NAME} (p. 2) states: "{MFA_ES}"'


def test_unrelated_or_weak_spanish_text_gives_no_proposal(api, setup, db):  # noqa: F811
    unrelated = "\n\n".join(case["text"] for case in CASES if not case["expected"])
    document(db, setup.organization, unrelated, name="reglamento-interno.txt")
    # One core term on its own scores 0.55, under the 0.65 a proposal needs.
    document(db, setup.organization, "El banco ofrece doble factor.", name="banco.txt")

    assert generate(api, setup) == []


def test_the_representative_confirms_corrects_or_rejects_a_spanish_proposal(api, setup, db):  # noqa: F811
    document(db, setup.organization, POLICY_ES, name=POLICY_NAME)
    proposals = {proposal["control_code"]: proposal for proposal in generate(api, setup)}

    confirmed = decide(api, setup, proposals["PR.AA-03"], "confirm").json()
    assert (confirmed["state"], confirmed["final_text"]) == ("confirmed", proposals["PR.AA-03"]["proposed_text"])

    correction = "  Solo revisamos los permisos del ERP, una vez al año; los de Microsoft 365 no se revisan.  "
    corrected = decide(api, setup, proposals["PR.AA-05"], "correct", text=correction).json()
    assert (corrected["state"], corrected["final_text"]) == ("corrected", correction.strip())

    # Neither decision verifies the document or sets a status.
    assert db.query(ControlResult).filter_by(assessment_id=setup.assessment.id).count() == 0


def test_a_rejected_spanish_proposal_is_not_proposed_again(api, setup, db):  # noqa: F811
    document(db, setup.organization, POLICY_ES, name=POLICY_NAME)
    proposal = next(item for item in generate(api, setup) if item["control_code"] == "PR.AA-03")

    assert decide(api, setup, proposal, "reject").json()["state"] == "rejected"
    states = {item["control_code"]: item["state"] for item in generate(api, setup)}
    assert states == {"PR.AA-03": "rejected", "PR.AA-05": "proposed"}


# --- The interview with an accepted Spanish answer ------------------------------------------


def spanish_answer(state="confirmed", text=None):
    return DocumentAnswer(
        proposal_id="11111111-0000-0000-0000-000000000001",
        state=state,
        control_code="PR.AA-03",
        file_name=POLICY_NAME,
        reference="document_span:11111111-1111-1111-1111-111111111111#page=2",
        excerpt=MFA_ES,
        text=text or f'Our {POLICY_NAME} (p. 2) states: "{MFA_ES}"',
    )


def test_an_accepted_spanish_answer_is_shown_as_written_and_never_reaches_a_prompt():
    def scripted():
        return FakeLLM({
            "interpret_answer": lambda _u: I(category="unsure", specificity="vague"),
            "generate_follow_up": lambda _u: FollowUpQuestion(question="Who in the organization would know?"),
        })

    with_document, without_document = scripted(), scripted()
    nodes, _ = make_with_documents(with_document, spanish_answer())
    plain, _ = make(without_document)

    shown = nodes.ask_question(initial_state("org", "a1", ["IAM-01"]))["pending_message"]
    assert f'{POLICY_NAME} says: "{MFA_ES}"' in shown
    assert shown.endswith(pytest_kb().get("IAM-01").text)

    s = run_scripted(nodes, initial_state("org", "a1", ["IAM-01"]), ["La verdad no sé."])
    run_scripted(plain, initial_state("org", "a1", ["IAM-01"]), ["La verdad no sé."])
    assert with_document.calls == without_document.calls
    assert not any(MFA_ES in user for _, user in with_document.calls)
    assert s["last_step"]["rule_id"] == "rule:unsure_ask_owner"
