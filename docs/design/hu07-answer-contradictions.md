# HU-07: contradictions between answers in the same interview

Jira: AGRC-197. Design approved by the PO on 3 December 2026.

## What counts as a contradiction

In csf-0.3 most subcategories are informed by several questions, and the questions deliberately ask
about different aspects. "MFA for administrators: yes" and "MFA for everyone outside the office: no"
make PR.AA-03 partially implemented; that is not a contradiction, and `rule:combined_answers` already
sends answers that differ to review.

A contradiction is two answers that cannot both be true. Those pairs are written down as
**consistency rules** in the knowledge base (`consistency_rules` in `kb_csf_0_3.yaml`): if the
participant says the rule's question is implemented or partially implemented, but every required
question answered in the same interview is not implemented, the answers contradict each other. For
example, a policy cannot be reviewed on a schedule (ISM-02) if there is no policy (ISM-01). The rules
are provisional until Aligo confirms them; see `docs/knowledge-base/csf-0.3.md`, section 7a.

Rules were chosen over "any difference in status" because the latter flags most csf-0.3 interviews
for reasons that are not contradictions. A model is not used: it would add a slow call per answer on
the Beta's GPU, and the same answers must always give the same result.

## How it works

1. **When.** Each time the agent closes a question, `app/agent/consistency.py` checks the rules that
   name that question against the answers already closed in the same interview session. A rule is
   checked only when all of its questions that the session asks have been answered, so each
   contradiction is found exactly once, whichever answer comes last. A required question the session
   does not ask is ignored; with none asked, the rule says nothing.
2. **Recorded.** The agent records a `contradiction_detected` decision with rule
   `rule:answer-consistency` (version 0.1.0) and no model. It cites the turns of both answers, the
   dependent answer's first, and its output names the rule, each question with its status and how
   many turns it cites. It is saved with the interview's other traces.
3. **Effect.** No status changes. The result of the answer that completed the contradiction is sent
   to human review; the earlier result is already saved and cannot change. A later answer of the same
   session that is combined with the contradicted answer for a shared subcategory (AGRC-172) sends
   that combined status to review too, because it rests on an answer in doubt.
4. **Shown.** The HU-14 consistency view (`GET .../contradictions` and the "Possible contradictions"
   section in Expert review) shows it as `answer_vs_answer`, for every subcategory the two questions
   map to, with each side referencing its own answer. The Cynomi export takes it from there too.

## Not included

- Asking the participant during the interview which answer is right (decided: later, if time allows).
- Answers from different interview sessions of the same assessment (PO decision, 3 December 2026).
  Since AGRC-228 a new session skips the questions earlier sessions answered, so after a restart or
  with a second representative a rule whose questions fall in different sessions is not checked.
  Since AGRC-260 the new session knows the earlier answers, so a required question an earlier session
  answered as in place still makes the rule hold: no contradiction is reported against an inventory,
  policy or backup the participant already confirmed. An earlier answer never starts a contradiction.
- The demo knowledge base (demo-0.2) has no rules.
