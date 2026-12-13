"""Keep recorded reasoning distinct from evidence verification performed later."""

HISTORICAL_EVIDENCE_NOTICE = (
    "Recorded explanation at assessment time (historical). "
    "Evidence verification may have changed since this explanation was recorded; "
    "see the current linked evidence verification separately."
)


def recorded_explanation(explanation: str, *, evidence_was_requested: bool) -> str:
    """Label evidence-request reasoning without rewriting or persisting the original text.

    The saved evidence_pending flag describes the result when it was produced.
    Verification and withdrawal change the current evidence state independently.
    Do not infer that a file is verified from the explanation's wording.
    """
    if not evidence_was_requested:
        return explanation
    return f"{HISTORICAL_EVIDENCE_NOTICE}\n\n{explanation}"
