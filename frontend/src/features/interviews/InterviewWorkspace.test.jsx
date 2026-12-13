import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../api/client.js";
import { listAssessments } from "../assessments/api.js";
import { listOrganizations, uploadEvidence } from "../organizations/api.js";
import {
  decideAnswerProposal,
  generateAnswerProposals,
  getInterview,
  getKickoffStatus,
  openInterview,
  submitInterviewTurn,
} from "./api.js";
import InterviewWorkspace from "./InterviewWorkspace.jsx";

vi.mock("./api.js", () => ({
  openInterview: vi.fn(),
  getInterview: vi.fn(),
  getKickoffStatus: vi.fn(),
  submitInterviewTurn: vi.fn(),
  generateAnswerProposals: vi.fn(),
  listAnswerProposals: vi.fn(),
  decideAnswerProposal: vi.fn(),
}));
vi.mock("../assessments/api.js", () => ({ listAssessments: vi.fn() }));
vi.mock("../organizations/api.js", () => ({ listOrganizations: vi.fn(), uploadEvidence: vi.fn() }));

const organizations = [{ id: "org-1", name: "Acme Corp" }];
const assessments = [
  {
    id: "assessment-1",
    title: "NIST CSF baseline",
    status: "in_progress",
    accepts_interviews: true,
  },
  { id: "assessment-2", title: "Old assessment", status: "completed", accepts_interviews: false },
];

function turn(overrides) {
  return {
    id: "turn-1",
    sequence_no: 1,
    speaker: "agent",
    participant_id: null,
    turn_type: "question",
    question_id: "question-1",
    replies_to_turn_id: null,
    content: "How do you manage user access?",
    ...overrides,
  };
}

function interview(overrides = {}) {
  return {
    organization_id: "org-1",
    organization_name: "Acme Corp",
    assessment_id: "assessment-1",
    assessment_title: "NIST CSF baseline",
    assessment_status: "in_progress",
    participant_id: "participant-1",
    session: { id: "session-1", closed: false },
    turns: [turn()],
    in_scope_controls: [
      { id: "control-1", code: "PR.AA-03", title: "Authentication" },
      { id: "control-2", code: "PR.AA-05", title: "Access permissions" },
    ],
    draft_results: [],
    resumed: false,
    ...overrides,
  };
}

function receipt(overrides = {}) {
  return {
    turn: turn({
      id: "turn-2",
      sequence_no: 2,
      speaker: "participant",
      turn_type: "answer",
      replies_to_turn_id: "turn-1",
      content: "We use Okta with MFA.",
    }),
    agent_turns: [
      turn({
        id: "turn-3",
        sequence_no: 3,
        turn_type: "follow_up",
        question_id: "question-2",
        content: "Who reviews access rights?",
      }),
    ],
    draft_results: [],
    session_closed: false,
    idempotent_replay: false,
    ...overrides,
  };
}

function proposal(overrides = {}) {
  return {
    id: "proposal-1",
    organization_id: "org-1",
    assessment_id: "assessment-1",
    assessment_control_id: "control-1",
    control_code: "PR.AA-03",
    control_title: "Authentication",
    evidence_file_id: "file-1",
    file_name: "access-policy.pdf",
    reference: "document_span:file-1#page=4",
    locator: { page: 4, section: "Access control", char_start: 20, char_end: 80 },
    excerpt: "All administrator accounts must use multi-factor authentication.",
    proposed_text:
      'Our access-policy.pdf (p. 4) states: "All administrator accounts must use multi-factor authentication."',
    match_confidence: 0.75,
    matcher_version: "passage-matcher-v1",
    prompt_id: "rule:evidence-answer-proposal",
    prompt_version: "0.1",
    evidence_nature: "intent",
    verification: "not_verified",
    state: "proposed",
    final_text: null,
    decided_by_user_id: null,
    decided_at: null,
    created_at: "2026-11-29T20:00:00Z",
    ...overrides,
  };
}

async function openSelectedInterview() {
  const button = await screen.findByRole("button", {
    name: /^(Start|Resume|View|Open) interview$/,
  });
  await waitFor(() => expect(button).toBeEnabled());
  fireEvent.click(button);
  return screen.findByRole("log", { name: "Interview conversation" });
}

function answerBox() {
  return screen.getByLabelText("Your answer");
}

function sendAnswer(text) {
  fireEvent.change(answerBox(), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: /Send answer|Retry sending/ }));
}

function renderWorkspace(props = {}) {
  return render(<InterviewWorkspace accessToken="token-a" sessionId="user-a" {...props} />);
}

describe("InterviewWorkspace", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.sessionStorage.clear();
    listOrganizations.mockResolvedValue(organizations);
    listAssessments.mockResolvedValue(assessments);
    openInterview.mockResolvedValue(interview());
    getInterview.mockResolvedValue(interview());
    getKickoffStatus.mockResolvedValue(null);
    submitInterviewTurn.mockResolvedValue(receipt());
    uploadEvidence.mockResolvedValue({ info: "File uploaded and parsed successfully." });
    generateAnswerProposals.mockResolvedValue([]);
    decideAnswerProposal.mockImplementation(async (_org, _assessment, _proposalId, decision) =>
      proposal({
        state:
          decision.action === "confirm"
            ? "confirmed"
            : decision.action === "correct"
              ? "corrected"
              : "rejected",
        final_text:
          decision.action === "confirm"
            ? proposal().proposed_text
            : decision.action === "correct"
              ? decision.text
              : null,
      }),
    );
  });

  it("restores a saved assessment after confirming it is available", async () => {
    window.sessionStorage.setItem(
      "agrc.workspace-selection:user-a:interview:org-1",
      "assessment-2",
    );
    renderWorkspace();
    await waitFor(() => expect(screen.getByLabelText("Assessment")).toHaveValue("assessment-2"));
  });

  it("requires a representative to decide document proposals before starting the interview", async () => {
    generateAnswerProposals.mockResolvedValue([proposal()]);
    renderWorkspace({
      initialAssessmentId: "assessment-1",
      canReviewAnswerProposals: true,
    });

    expect(
      await screen.findByRole("heading", { name: "Review document suggestions" }),
    ).toBeInTheDocument();
    const startButton = screen.getByRole("button", { name: "Review document suggestions" });
    expect(startButton).toBeDisabled();

    fireEvent.click(await screen.findByRole("button", { name: "Confirm suggestion" }));

    await waitFor(() => expect(startButton).toBeEnabled());
    expect(decideAnswerProposal).toHaveBeenCalledWith(
      "org-1",
      "assessment-1",
      "proposal-1",
      { action: "confirm" },
      "token-a",
    );
  });

  it("selects the single organization and assessment and shows the first question", async () => {
    renderWorkspace({ initialAssessmentId: "assessment-1" });

    const log = await openSelectedInterview();

    expect(openInterview).toHaveBeenCalledWith("org-1", "assessment-1", "token-a");
    expect(log).toHaveTextContent("How do you manage user access?");
    expect(screen.getByText("2 controls in scope")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "NIST CSF baseline" })).toBeInTheDocument();
    expect(log).toHaveTextContent("Agentic GRC Assistant");
    expect(screen.queryByText("Example evidence.")).not.toBeInTheDocument();
  });

  it("tells the participant to enter synthetic data only while a hosted model is in use", async () => {
    openInterview.mockResolvedValue(interview({ hosted_model: true }));
    renderWorkspace({ initialAssessmentId: "assessment-1" });

    await openSelectedInterview();

    expect(screen.getByRole("note")).toHaveTextContent("Enter synthetic test data only");
  });

  it("shows no hosted-model notice with the local model", async () => {
    renderWorkspace({ initialAssessmentId: "assessment-1" });

    await openSelectedInterview();

    expect(screen.queryByText(/hosted AI model/)).not.toBeInTheDocument();
  });

  it("labels the participant's own turns and gives an example for the active evidence request", async () => {
    openInterview.mockResolvedValue(
      interview({
        turns: [
          turn({
            speaker: "participant",
            participant_id: "participant-other",
            turn_type: "answer",
            content: "Earlier answer",
          }),
          turn({
            id: "turn-2",
            sequence_no: 2,
            speaker: "participant",
            participant_id: "participant-1",
            turn_type: "answer",
            content: "We use MFA.",
          }),
          turn({
            id: "turn-3",
            sequence_no: 3,
            turn_type: "evidence_request",
            evidence_control_code: "PR.AA-03",
            content: "Could you provide supporting documentation?",
            evidence_examples: [
              "A redacted MFA registration report",
              "An administrator access policy",
            ],
          }),
        ],
      }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1", participantName: "Alex Example" });

    const log = await openSelectedInterview();
    expect(log).toHaveTextContent("ParticipantEarlier answer");
    expect(log).toHaveTextContent("Alex ExampleWe use MFA.");
    const upload = screen.getByRole("button", { name: /Drag and drop files here/ });
    expect(upload).toHaveAccessibleDescription(/redacted MFA registration report/);
    expect(upload).toHaveAccessibleDescription(/administrator access policy/);
  });

  it.each([[undefined], [[]]])(
    "uses a generic evidence example when structured examples are unavailable (%s)",
    async (examples) => {
      openInterview.mockResolvedValue(
        interview({
          turns: [
            turn({
              turn_type: "evidence_request",
              evidence_control_code: "PR.AA-03",
              evidence_examples: examples,
              content: "What could we look at to confirm it? For example: Do not use this.",
            }),
          ],
        }),
      );
      renderWorkspace({ initialAssessmentId: "assessment-1" });
      await openSelectedInterview();

      const upload = screen.getByRole("button", { name: /Drag and drop files here/ });
      expect(upload).toHaveAccessibleDescription(
        /Choose a redacted record that directly supports your answer/,
      );
      expect(upload).not.toHaveAccessibleDescription(/Do not use this/);
    },
  );

  it("celebrates a processed evidence upload until the participant starts typing", async () => {
    openInterview.mockResolvedValue(
      interview({
        turns: [turn({ turn_type: "evidence_request", evidence_control_code: "PR.AA-03" })],
      }),
    );
    const { container } = renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    fireEvent.change(container.querySelector('input[type="file"]'), {
      target: { files: [new File(["synthetic"], "mfa.txt", { type: "text/plain" })] },
    });

    expect(await screen.findByText("File uploaded and parsed successfully.")).toBeInTheDocument();
    expect(container.querySelector(".interview-avatar-figure")).toHaveClass(
      "interview-avatar-success",
    );

    fireEvent.change(answerBox(), { target: { value: "Here is our MFA policy." } });
    expect(container.querySelector(".interview-avatar-figure")).toHaveClass(
      "interview-avatar-typing",
    );

    fireEvent.blur(answerBox());
    expect(container.querySelector(".interview-avatar-figure")).toHaveClass(
      "interview-avatar-idle",
    );
  });

  it("does not allow starting an interview for a completed assessment", async () => {
    renderWorkspace();

    const assessmentSelect = await screen.findByLabelText("Assessment");
    await waitFor(() => expect(assessmentSelect).toBeEnabled());
    fireEvent.change(assessmentSelect, { target: { value: "assessment-2" } });

    expect(await screen.findByRole("button", { name: "Start interview" })).toBeDisabled();
    expect(
      screen.getByText(/completed and no longer accepts interview answers/),
    ).toBeInTheDocument();
  });

  it("saves an answer with the question it replies to and shows the follow-up", async () => {
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    sendAnswer("  We use Okta with MFA.  ");

    const log = screen.getByRole("log", { name: "Interview conversation" });
    await waitFor(() => expect(log).toHaveTextContent("Who reviews access rights?"));
    expect(log).toHaveTextContent("We use Okta with MFA.");
    expect(submitInterviewTurn).toHaveBeenCalledTimes(1);
    const [organizationId, assessmentId, payload, token] = submitInterviewTurn.mock.calls[0];
    expect([organizationId, assessmentId, token]).toEqual(["org-1", "assessment-1", "token-a"]);
    expect(payload).toMatchObject({
      session_id: "session-1",
      content: "We use Okta with MFA.",
      question_id: "question-1",
      replies_to_turn_id: "turn-1",
    });
    expect(payload.client_request_id).toEqual(expect.any(String));
    expect(answerBox()).toHaveValue("");
    expect(screen.getByText("Follow-up")).toBeInTheDocument();
  });

  it("answers the latest agent turn on the next round", async () => {
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    sendAnswer("We use Okta with MFA.");
    await screen.findByText("Who reviews access rights?");

    sendAnswer("The IT manager, quarterly.");

    await waitFor(() => expect(submitInterviewTurn).toHaveBeenCalledTimes(2));
    expect(submitInterviewTurn.mock.calls[1][2]).toMatchObject({
      question_id: "question-2",
      replies_to_turn_id: "turn-3",
    });
    expect(submitInterviewTurn.mock.calls[1][2].client_request_id).not.toBe(
      submitInterviewTurn.mock.calls[0][2].client_request_id,
    );
  });

  it("uses the shared assessment status label for assessments awaiting review", async () => {
    listAssessments.mockResolvedValue([
      {
        id: "review-1",
        title: "Review assessment",
        status: "awaiting_review",
        accepts_interviews: true,
      },
    ]);
    renderWorkspace();

    expect(
      await screen.findByRole("option", {
        name: "Review assessment · Awaiting review",
      }),
    ).toBeInTheDocument();
    // A second participant can still answer while results await review.
    expect(screen.queryByText(/no longer accepts interview answers/)).not.toBeInTheDocument();
  });

  it("does not send a blank answer", async () => {
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    fireEvent.change(answerBox(), { target: { value: "   " } });

    expect(screen.getByRole("button", { name: "Send answer" })).toBeDisabled();
    expect(submitInterviewTurn).not.toHaveBeenCalled();
  });

  it("shows a closed interview as fully processed while identifying unassessed questions", async () => {
    openInterview.mockResolvedValue(
      interview({
        session: { id: "session-1", closed: true },
        progress: {
          completed: 35,
          total: 35,
          remaining: 0,
          percentage: 100,
          not_assessed: 2,
          questions: [
            { code: "DATA-02", module: "Data", completed: true, not_assessed: true },
            { code: "ISM-02", module: "Governance", completed: true, not_assessed: true },
            { code: "IAM-01", module: "Access", completed: true, not_assessed: false },
          ],
        },
      }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    expect(screen.getByText("Assessment progress: 35 of 35 questions")).toBeInTheDocument();
    expect(screen.getByText("0 remaining · 100%")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("value", "35");
    expect(screen.getByText(/2 questions not assessed/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("View completed and remaining questions"));
    expect(
      screen.getByText("DATA-02 · Data — Not assessed · consultant review required"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("ISM-02 · Governance — Not assessed · consultant review required"),
    ).toBeInTheDocument();
    expect(screen.getByText("IAM-01 · Access — Completed")).toBeInTheDocument();
  });

  it("shows persisted question progress and updates it from the answer receipt", async () => {
    const initialProgress = {
      completed: 0,
      total: 2,
      remaining: 2,
      percentage: 0,
      questions: [
        { code: "IAM-01", module: "Access", completed: false },
        { code: "IAM-02", module: "Access", completed: false },
      ],
    };
    openInterview.mockResolvedValue(interview({ progress: initialProgress }));
    submitInterviewTurn.mockResolvedValue(
      receipt({
        progress: {
          ...initialProgress,
          completed: 1,
          remaining: 1,
          percentage: 50,
          questions: [
            { ...initialProgress.questions[0], completed: true },
            initialProgress.questions[1],
          ],
        },
      }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    expect(screen.getByText("Assessment progress: 0 of 2 questions")).toBeInTheDocument();
    fireEvent.click(screen.getByText("View completed and remaining questions"));
    expect(screen.getByText("IAM-01 · Access — Remaining")).toBeInTheDocument();

    sendAnswer("We use Okta with MFA.");
    expect(await screen.findByText("Assessment progress: 1 of 2 questions")).toBeInTheDocument();
    expect(screen.getByText("IAM-01 · Access — Completed")).toBeInTheDocument();
  });

  it("sends one request when the answer is submitted twice while saving", async () => {
    let resolveTurn;
    submitInterviewTurn.mockReturnValue(
      new Promise((resolve) => {
        resolveTurn = resolve;
      }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    fireEvent.change(answerBox(), { target: { value: "We use Okta with MFA." } });
    const form = answerBox().closest("form");
    fireEvent.submit(form);
    fireEvent.submit(form);

    expect(submitInterviewTurn).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("status")).toHaveTextContent("reviewing your answer");
    expect(answerBox()).toBeDisabled();

    resolveTurn(receipt());
    await screen.findByText("Who reviews access rights?");
  });

  it("keeps the answer and retries with the same request id after a temporary failure", async () => {
    submitInterviewTurn
      .mockRejectedValueOnce(new ApiError(503, { detail: "Agent unavailable" }))
      .mockResolvedValueOnce(receipt());
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    sendAnswer("We use Okta with MFA.");

    expect(await screen.findByRole("alert")).toHaveTextContent("unavailable");
    expect(answerBox()).toHaveValue("We use Okta with MFA.");

    fireEvent.click(screen.getByRole("button", { name: "Retry sending" }));

    await screen.findByText("Who reviews access rights?");
    expect(submitInterviewTurn.mock.calls[1][2].client_request_id).toBe(
      submitInterviewTurn.mock.calls[0][2].client_request_id,
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("uses a new request id when the answer is edited after a failure", async () => {
    submitInterviewTurn
      .mockRejectedValueOnce(new ApiError(503, { detail: "Agent unavailable" }))
      .mockResolvedValueOnce(receipt());
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    sendAnswer("We use Okta.");
    await screen.findByRole("alert");
    sendAnswer("We use Okta with MFA.");

    await screen.findByText("Who reviews access rights?");
    expect(submitInterviewTurn.mock.calls[1][2].client_request_id).not.toBe(
      submitInterviewTurn.mock.calls[0][2].client_request_id,
    );
  });

  it("shows the API message when the answer is rejected", async () => {
    submitInterviewTurn.mockRejectedValue(
      new ApiError(409, { detail: "This question already has a result." }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    sendAnswer("We use Okta with MFA.");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This question already has a result.",
    );
    expect(screen.getByRole("button", { name: "Send answer" })).toBeEnabled();
  });

  it("reloads the transcript when the answer was already recorded", async () => {
    submitInterviewTurn.mockResolvedValue(receipt({ agent_turns: [], idempotent_replay: true }));
    getInterview.mockResolvedValue(
      interview({
        turns: [turn(), receipt().turn, receipt().agent_turns[0]],
      }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    sendAnswer("We use Okta with MFA.");

    await screen.findByText("Who reviews access rights?");
    expect(getInterview).toHaveBeenCalledWith("org-1", "assessment-1", "session-1", "token-a");
  });

  it("shows a completion message and no answer form when the interview ends", async () => {
    submitInterviewTurn.mockResolvedValue(receipt({ agent_turns: [], session_closed: true }));
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();

    sendAnswer("We use Okta with MFA.");

    expect(await screen.findByText(/The interview is complete/)).toBeInTheDocument();
    expect(document.querySelector(".interview-avatar-figure")).toHaveClass(
      "interview-avatar-completed",
    );
    expect(screen.queryByLabelText("Your answer")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Change assessment" }));
    expect(screen.getByRole("button", { name: "View interview" })).toBeEnabled();
  });

  it("resumes a conversation in progress with the earlier answers", async () => {
    getKickoffStatus.mockResolvedValue(interview().session);
    openInterview.mockResolvedValue(
      interview({
        resumed: true,
        turns: [turn(), receipt().turn, receipt().agent_turns[0]],
      }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });

    const button = await screen.findByRole("button", { name: "Resume interview" });
    fireEvent.click(button);
    const log = await screen.findByRole("log");

    expect(log).toHaveTextContent("We use Okta with MFA.");
    expect(log).toHaveTextContent("Who reviews access rights?");
  });

  it("opens a completed kickoff transcript without posting a new session", async () => {
    const session = { id: "session-1", closed: true, ended_at: "2026-11-11T20:00:00Z" };
    getKickoffStatus.mockResolvedValue(session);
    getInterview.mockResolvedValue(interview({ session, turns: [turn(), receipt().turn] }));
    renderWorkspace({ initialAssessmentId: "assessment-1" });

    expect(await screen.findByText("Interview status: Completed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "View interview" }));
    expect(await screen.findByText(/The interview is complete/)).toBeInTheDocument();
    expect(getInterview).toHaveBeenCalledWith("org-1", "assessment-1", "session-1", "token-a");
    expect(openInterview).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Your answer")).not.toBeInTheDocument();
  });

  it("keeps the existing open action available when the status request fails", async () => {
    getKickoffStatus.mockRejectedValue(new ApiError(503, { detail: "Unavailable" }));
    renderWorkspace({ initialAssessmentId: "assessment-1" });

    fireEvent.click(await screen.findByRole("button", { name: "Open interview" }));
    expect(await screen.findByRole("log")).toBeInTheDocument();
    expect(openInterview).toHaveBeenCalledWith("org-1", "assessment-1", "token-a");
  });

  it("shows the updated transcript when the same interview is opened again", async () => {
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    expect(screen.queryByText("Who reviews access rights?")).not.toBeInTheDocument();
    openInterview.mockResolvedValue(
      interview({
        resumed: true,
        turns: [turn(), receipt().turn, receipt().agent_turns[0]],
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Change assessment" }));
    fireEvent.click(screen.getByRole("button", { name: /^(Start|Resume|View|Open) interview$/ }));

    expect(await screen.findByText("Who reviews access rights?")).toBeInTheDocument();
    expect(screen.getByText("We use Okta with MFA.")).toBeInTheDocument();
    expect(openInterview).toHaveBeenCalledTimes(2);
  });

  it("applies a closed session when the interview is opened again", async () => {
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    openInterview.mockResolvedValue(
      interview({
        resumed: true,
        session: { id: "session-1", closed: true },
        turns: [turn(), receipt().turn],
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Change assessment" }));
    fireEvent.click(screen.getByRole("button", { name: /^(Start|Resume|View|Open) interview$/ }));

    expect(await screen.findByText(/The interview is complete/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Your answer")).not.toBeInTheDocument();
  });

  it("recovers the transcript by reopening after a failed refresh", async () => {
    submitInterviewTurn.mockResolvedValue(receipt({ agent_turns: [], idempotent_replay: true }));
    getInterview.mockRejectedValue(new ApiError(503, { detail: "Unavailable" }));
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    sendAnswer("We use Okta with MFA.");
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be refreshed");
    expect(screen.queryByText("Who reviews access rights?")).not.toBeInTheDocument();
    openInterview.mockResolvedValue(
      interview({
        resumed: true,
        turns: [turn(), receipt().turn, receipt().agent_turns[0]],
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Change assessment" }));
    fireEvent.click(screen.getByRole("button", { name: /^(Start|Resume|View|Open) interview$/ }));

    expect(await screen.findByText("Who reviews access rights?")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("opens a finished interview read-only", async () => {
    openInterview.mockResolvedValue(
      interview({
        session: { id: "session-1", closed: true },
        turns: [turn(), receipt().turn],
      }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });

    await openSelectedInterview();

    expect(screen.getByText(/The interview is complete/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Your answer")).not.toBeInTheDocument();
  });

  it("never shows draft results", async () => {
    openInterview.mockResolvedValue(
      interview({
        draft_results: [
          {
            id: "result-1",
            control_code: "PR.AA-03",
            status: "not_implemented",
            explanation: "Secret draft",
          },
        ],
      }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });

    await openSelectedInterview();

    expect(screen.queryByText(/Secret draft/)).not.toBeInTheDocument();
    expect(screen.queryByText(/not_implemented/)).not.toBeInTheDocument();
  });

  it("shows why an interview cannot be opened", async () => {
    openInterview.mockRejectedValue(
      new ApiError(409, { detail: "This assessment has no in-scope controls." }),
    );
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    const button = await screen.findByRole("button", {
      name: /^(Start|Resume|View|Open) interview$/,
    });
    await waitFor(() => expect(button).toBeEnabled());

    fireEvent.click(button);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This assessment has no in-scope controls.",
    );
    expect(screen.queryByRole("log")).not.toBeInTheDocument();
  });

  it("ignores an interview that finishes opening after another assessment was chosen", async () => {
    let resolveOpen;
    openInterview.mockReturnValue(
      new Promise((resolve) => {
        resolveOpen = resolve;
      }),
    );
    listAssessments.mockResolvedValue([
      assessments[0],
      {
        id: "assessment-3",
        title: "Second assessment",
        status: "in_progress",
        accepts_interviews: true,
      },
    ]);
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    const button = await screen.findByRole("button", {
      name: /^(Start|Resume|View|Open) interview$/,
    });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);

    fireEvent.change(screen.getByLabelText("Assessment"), { target: { value: "assessment-3" } });
    resolveOpen(interview());

    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /^(Start|Resume|View|Open) interview$/ }),
      ).toBeEnabled(),
    );
    expect(screen.queryByRole("log")).not.toBeInTheDocument();
  });

  it("keeps the conversation and uses the refreshed token after a token refresh", async () => {
    const view = renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    fireEvent.change(answerBox(), { target: { value: "Half-written answer" } });

    view.rerender(<InterviewWorkspace accessToken="token-b" sessionId="user-a" />);

    expect(answerBox()).toHaveValue("Half-written answer");
    expect(listOrganizations).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
    await screen.findByText("Who reviews access rights?");
    expect(submitInterviewTurn.mock.calls[0][3]).toBe("token-b");
  });

  it("explains when the user has no organization", async () => {
    listOrganizations.mockResolvedValue([]);
    renderWorkspace();

    expect(await screen.findByText(/not a member of any organization/)).toBeInTheDocument();
  });

  it("retries the organization list without opening an interview", async () => {
    listOrganizations.mockRejectedValueOnce(new ApiError(502, {}));
    renderWorkspace();
    const retry = await screen.findByRole("button", { name: "Retry loading organizations" });
    expect(screen.getByRole("alert")).toHaveTextContent("temporarily unavailable");
    fireEvent.click(retry);
    await waitFor(() => expect(screen.getByLabelText("Organization")).toHaveValue("org-1"));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(listOrganizations).toHaveBeenCalledTimes(2);
    expect(openInterview).not.toHaveBeenCalled();
    expect(submitInterviewTurn).not.toHaveBeenCalled();
  });

  it("retries the assessment list without opening an interview", async () => {
    listAssessments.mockRejectedValueOnce(new ApiError(502, {}));
    renderWorkspace();
    fireEvent.click(await screen.findByRole("button", { name: "Retry loading assessments" }));
    expect(await screen.findByRole("option", { name: /NIST CSF baseline/ })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(listAssessments).toHaveBeenCalledTimes(2);
    expect(openInterview).not.toHaveBeenCalled();
    expect(submitInterviewTurn).not.toHaveBeenCalled();
  });

  it("shows an error when organizations cannot be loaded", async () => {
    listOrganizations.mockRejectedValue(new ApiError(401, { detail: "Unauthorized" }));
    renderWorkspace();

    expect(await screen.findByRole("alert")).toHaveTextContent("session has expired");
  });
  it("connects avatar attention to typing, blur, sending and a real response", async () => {
    let resolveTurn;
    submitInterviewTurn.mockReturnValue(
      new Promise((resolve) => {
        resolveTurn = resolve;
      }),
    );
    const { container } = renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    const avatar = () => container.querySelector(".interview-avatar-figure");
    expect(avatar()).toHaveClass("interview-avatar-idle");
    fireEvent.change(answerBox(), { target: { value: "We use MFA." } });
    expect(avatar()).toHaveClass("interview-avatar-typing");
    fireEvent.blur(answerBox());
    expect(avatar()).toHaveClass("interview-avatar-idle");
    sendAnswer("We use MFA.");
    expect(avatar()).toHaveClass("interview-avatar-processing");
    await act(async () => {
      resolveTurn(receipt());
    });
    expect(avatar()).toHaveClass("interview-avatar-idle");
    expect(screen.getByRole("log")).toHaveTextContent("Who reviews access rights?");
  });

  it("ends the typing gesture after a pause and cleans up on unmount", async () => {
    const { container, unmount } = renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    vi.useFakeTimers();
    try {
      fireEvent.change(answerBox(), { target: { value: "MFA" } });
      act(() => {
        vi.advanceTimersByTime(1200);
      });
      expect(container.querySelector(".interview-avatar-typing")).not.toBeNull();
      act(() => {
        vi.advanceTimersByTime(600);
      });
      expect(container.querySelector(".interview-avatar-idle")).not.toBeNull();
      fireEvent.change(answerBox(), { target: { value: "MFA enforced" } });
      // jsdom dispatches the draft's storage event on a 0 ms timer; only the typing timer may remain.
      act(() => {
        vi.advanceTimersByTime(0);
      });
      expect(vi.getTimerCount()).toBe(1);
      unmount();
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps the interview usable if the avatar image cannot load", async () => {
    const { container } = renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    fireEvent.error(container.querySelector(".interview-avatar-body"));
    expect(container.querySelector(".interview-avatar-figure")).toBeNull();
    sendAnswer("We use Okta with MFA.");
    expect(await screen.findByText("Who reviews access rights?")).toBeInTheDocument();
  });

  it("collapses selection on start and retains the answer when selection is toggled", async () => {
    renderWorkspace({ initialAssessmentId: "assessment-1" });
    await openSelectedInterview();
    expect(
      screen.queryByRole("button", { name: /^(Start|Resume|View|Open) interview$/ }),
    ).toBeNull();
    fireEvent.change(answerBox(), { target: { value: "Draft answer" } });
    fireEvent.click(screen.getByRole("button", { name: "Change assessment" }));
    expect(
      screen.getByRole("button", { name: /^(Start|Resume|View|Open) interview$/ }),
    ).toBeEnabled();
    expect(answerBox()).toHaveValue("Draft answer");
    fireEvent.click(screen.getByRole("button", { name: "Hide selection" }));
    expect(answerBox()).toHaveValue("Draft answer");
    expect(
      screen.queryByRole("button", { name: /^(Start|Resume|View|Open) interview$/ }),
    ).toBeNull();
  });

  describe("when the session expires mid-interview", () => {
    it("keeps the unsent answer and resends it with the same request id after signing in again", async () => {
      submitInterviewTurn.mockRejectedValueOnce(
        new ApiError(401, { detail: "A valid Supabase session is required." }),
      );
      const first = renderWorkspace({ initialAssessmentId: "assessment-1" });
      await openSelectedInterview();
      sendAnswer("We use Okta with MFA.");
      expect(await screen.findByRole("alert")).toHaveTextContent("session has expired");
      const firstRequestId = submitInterviewTurn.mock.calls[0][2].client_request_id;

      // Signing in again unmounts the workspace and mounts a new one.
      first.unmount();
      getKickoffStatus.mockResolvedValue({ id: "session-1", closed: false });
      renderWorkspace({ accessToken: "token-b", initialAssessmentId: "assessment-1" });
      await openSelectedInterview();

      expect(answerBox()).toHaveValue("We use Okta with MFA.");
      fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
      await screen.findByText("Who reviews access rights?");
      const retry = submitInterviewTurn.mock.calls[1];
      expect(retry[2]).toMatchObject({
        client_request_id: firstRequestId,
        replies_to_turn_id: "turn-1",
      });
      expect(retry[3]).toBe("token-b");
      expect(window.sessionStorage.getItem("agrc.interview-draft:session-1")).toBeNull();
    });

    it("does not restore a draft written for a question that is no longer open", async () => {
      const first = renderWorkspace({ initialAssessmentId: "assessment-1" });
      await openSelectedInterview();
      fireEvent.change(answerBox(), { target: { value: "Answer to the old question" } });
      first.unmount();

      const answered = interview({
        turns: [turn(), receipt().turn, ...receipt().agent_turns],
      });
      openInterview.mockResolvedValue(answered);
      renderWorkspace({ initialAssessmentId: "assessment-1" });
      await openSelectedInterview();

      expect(answerBox()).toHaveValue("");
    });

    it("starts a new request id when the restored answer is edited", async () => {
      submitInterviewTurn.mockRejectedValueOnce(new ApiError(401, {}));
      const first = renderWorkspace({ initialAssessmentId: "assessment-1" });
      await openSelectedInterview();
      sendAnswer("We use MFA.");
      await screen.findByRole("alert");
      const firstRequestId = submitInterviewTurn.mock.calls[0][2].client_request_id;
      first.unmount();

      renderWorkspace({ initialAssessmentId: "assessment-1" });
      await openSelectedInterview();
      sendAnswer("We use MFA for every administrator.");
      await screen.findByText("Who reviews access rights?");

      expect(submitInterviewTurn.mock.calls[1][2].client_request_id).not.toBe(firstRequestId);
    });
  });

  it.each(["Start interview", "Resume interview"])(
    "allows %s after an explicit choice to continue without unavailable suggestions",
    async (label) => {
      if (label === "Resume interview") {
        getKickoffStatus.mockResolvedValue(interview().session);
      }
      generateAnswerProposals.mockRejectedValue(
        new ApiError(409, { detail: "Questions cannot be identified." }),
      );
      renderWorkspace({
        initialAssessmentId: "assessment-1",
        canReviewAnswerProposals: true,
      });

      const continueButton = await screen.findByRole("button", {
        name: "Continue without suggestions",
      });
      expect(screen.getByRole("alert")).toHaveTextContent("Questions cannot be identified.");
      expect(openInterview).not.toHaveBeenCalled();
      expect(screen.getByText(/can no longer be accepted/)).toBeInTheDocument();

      fireEvent.click(continueButton);
      const openButton = await screen.findByRole("button", { name: label });
      await waitFor(() => expect(openButton).toBeEnabled());
      fireEvent.click(openButton);

      expect(await screen.findByRole("log")).toBeInTheDocument();
      expect(openInterview).toHaveBeenCalledWith("org-1", "assessment-1", "token-a");
      expect(decideAnswerProposal).not.toHaveBeenCalled();
    },
  );

  it("allows viewing a finished interview in an open assessment despite suggestion failure", async () => {
    let resolveStatus;
    getKickoffStatus.mockReturnValue(
      new Promise((resolve) => {
        resolveStatus = resolve;
      }),
    );
    generateAnswerProposals.mockRejectedValue(
      new ApiError(409, { detail: "Questions cannot be identified." }),
    );
    const session = { id: "session-1", closed: true, ended_at: "2026-11-30T00:00:00Z" };
    getInterview.mockResolvedValue(interview({ session, turns: [turn()] }));
    renderWorkspace({
      initialAssessmentId: "assessment-1",
      canReviewAnswerProposals: true,
    });

    await screen.findByRole("alert");
    await act(async () => resolveStatus(session));

    const view = await screen.findByRole("button", { name: "View interview" });
    expect(view).toBeEnabled();
    fireEvent.click(view);

    expect(await screen.findByText(/The interview is complete/)).toBeInTheDocument();
    expect(getInterview).toHaveBeenCalledWith("org-1", "assessment-1", "session-1", "token-a");
    expect(openInterview).not.toHaveBeenCalled();
  });

  it("does not carry continuation without suggestions into another assessment", async () => {
    listAssessments.mockResolvedValue([
      assessments[0],
      { ...assessments[0], id: "assessment-3", title: "Second assessment" },
    ]);
    generateAnswerProposals
      .mockRejectedValueOnce(new ApiError(503, { detail: "Unavailable." }))
      .mockResolvedValueOnce([proposal({ assessment_id: "assessment-3" })]);
    renderWorkspace({
      initialAssessmentId: "assessment-1",
      canReviewAnswerProposals: true,
    });
    fireEvent.click(await screen.findByRole("button", { name: "Continue without suggestions" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Start interview" })).toBeEnabled(),
    );

    fireEvent.change(screen.getByLabelText("Assessment"), {
      target: { value: "assessment-3" },
    });

    await screen.findByRole("button", { name: "Confirm suggestion" });
    expect(screen.getByRole("button", { name: "Review document suggestions" })).toBeDisabled();
    expect(openInterview).not.toHaveBeenCalled();
  });
});
