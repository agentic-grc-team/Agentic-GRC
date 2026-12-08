# HU-14: contradictions between evidence sources

Jira: AGRC-186 (story), AGRC-187 (detection), AGRC-188 (expert review), AGRC-189 (tests).

## What it does

For each in-scope control of an assessment, the detector compares what each kind of source says. It is built on the normalized evidence items from AGRC-182 (`app/services/evidence_items.py`).

| Source | Says "in place" | Says "not in place" | Not compared |
|---|---|---|---|
| Interview: the newest agent status decision about the control, through the answer it cites | `implemented` | `not_implemented` | partial, not applicable, not assessed |
| Documents: an HU-12 passage or an HU-13 document answer about the control | the policy requires it | — | passages with a negation or "optional" |
| Microsoft 365: a check of the newest snapshot | `pass` | `fail` | `not_available` |

A file that is only linked, with no passage, is never compared.

Pairs that disagree become flags:

- `answer_vs_document`: the organization said "no", but its document requires the control. This is the HU-14 case: a written policy that may not be applied in practice.
- `answer_vs_configuration`: the answer and the tenant check disagree, in either direction.
- `document_vs_configuration`: the document requires the control, but the tenant does not enforce it.

Each flag carries both sides, each with its item ID, its trace reference (`interview_turn:`, `document_span:`, `tenant_configuration:`), its content and its assurance.

Every control gets one of three verdicts:

- `contradiction`: at least one flag.
- `consistent`: two or more kinds of source give comparable evidence, and they agree.
- `insufficient_evidence`: fewer than two kinds of source give comparable evidence. The control gets a note saying why. **Missing evidence is never a contradiction.**

## False positives

The document matcher is lexical, so the detector is conservative:

- A passage with a negation (English or Spanish: not, no, never, without, isn't, optional, nunca, sin, ni, opcional…) is ambiguous, so it is left out. "MFA is not required" is never read as "MFA is required". Phrases that only contain a negation word but still state a requirement ("without exception", "no later than", "no more than", "sin excepción", "no más tarde de") are not treated as negations.
- Each document is compared once per control, through its strongest item. That item is an accepted document answer, then a proposed answer, then the passage with the highest confidence. So one policy with five matching sentences gives one flag, not five.
- Only the newest interview decision counts, so an answer the organization later corrected does not keep raising flags.

The flag text says whether the document side is a confirmed document answer or an unconfirmed passage match.

Known limitation: the passage still comes from the lexical matcher. A passage can be about the control without requiring it ("MFA was discussed in the meeting"). The consultant decides, and the reference is in the flag.

## Where it shows

- `GET /api/v1/organizations/{org}/assessments/{id}/contradictions?control_code=` for administrators, consultants and platform administrators. Representatives get 403 and non-members get 404.
- `GET /api/v1/expert-reviews/{result_id}/evidence` now includes `consistency` for the result's control. The review panel shows a "Possible contradictions" section with both sources and their references, apart from the ordinary evidence.

HU-07 adds contradictions between two answers of the same interview (`answer_vs_answer`), which the
agent records while the interview runs; see `docs/design/hu07-answer-contradictions.md`.

## What it never does

It is a read model: nothing is stored, and the detector version is `rule:contradiction-0.1`. It never changes an answer, a document answer, a control result, a review or a trace. A contradiction is a flag for the consultant, who keeps the final decision.
