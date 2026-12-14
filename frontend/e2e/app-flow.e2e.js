import { expect, test } from "@playwright/test";

import { AssessmentPage } from "./pages/assessment.page.js";
import { EvidencePage } from "./pages/evidence.page.js";
import { ExpertReviewPage } from "./pages/expert-review.page.js";
import { LoginPage } from "./pages/login.page.js";
import { OnboardingPage } from "./pages/onboarding.page.js";
import { ReportPage } from "./pages/report.page.js";
import {
  installMockBackend,
  seededAssessment,
  seededOrganization,
} from "./support/mock-backend.js";

test("admin completes organization, assessment, evidence, review, and report flow", async ({
  page,
}) => {
  const backend = await installMockBackend(page);
  const login = new LoginPage(page);

  await login.open();
  await login.signIn();

  const onboarding = new OnboardingPage(page);
  await expect(page.getByRole("heading", { name: "Set up an organization" })).toBeVisible();
  await onboarding.createOrganization("Northstar Health");
  await expect(page.getByRole("heading", { level: 1, name: "Northstar Health" })).toBeVisible();

  await onboarding.invite("consultant@example.test");
  await expect(page.getByRole("status")).toContainText("invitation email was sent");

  const assessments = new AssessmentPage(page);
  await assessments.open();
  await expect(page.getByText("This organization has no assessments yet.")).toBeVisible();
  await assessments.create("Q4 identity review");
  await expect(page.getByRole("heading", { name: "Q4 identity review" })).toBeVisible();
  await expect(
    page.getByRole("list", { name: "Controls in PR.AA" }).getByText("PR.AA-03"),
  ).toBeVisible();
  await expect(page.getByText("demo-0.2")).toBeVisible();

  const evidence = new EvidencePage(page);
  await evidence.open();
  await evidence.uploadTextFile("access-policy.txt", "Access reviews are performed quarterly.");
  await expect(evidence.section).toContainText("File uploaded and parsed successfully.");
  await evidence.attachTo("PR.AA-03", "access-policy.txt");
  await expect(
    evidence.section.getByRole("list", { name: "Documents attached to PR.AA-03" }),
  ).toContainText("access-policy.txt");

  const reviews = new ExpertReviewPage(page);
  await reviews.open();
  await expect(page.getByRole("heading", { name: "PR.AA-03" })).toBeVisible();
  await expect(
    page.getByText("The uploaded access policy describes the review cadence."),
  ).toBeVisible();
  await expect(page.getByText("access-policy.txt")).toBeVisible();
  await reviews.accept();
  await expect(page.getByRole("heading", { name: "Assessment review complete" })).toBeVisible();
  await expect(page.getByRole("status")).toContainText("The result was successfully accepted.");

  const report = new ReportPage(page);
  await report.open();
  await expect(page.getByRole("heading", { name: "Q4 identity review" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Reviewed results" })).toContainText(
    "Partially implemented",
  );
  await report.downloadPdf();
  await expect(page.getByRole("status")).toContainText("Report downloaded.");

  expect(backend.organizations).toHaveLength(1);
  expect(backend.organizations[0].name).toBe("Northstar Health");
  expect(backend.invitations).toEqual([{ email: "consultant@example.test", role: "consultant" }]);
  expect(backend.assessments[0].title).toBe("Q4 identity review");
  expect(backend.uploadedEvidence[0].original_filename).toBe("access-policy.txt");
  expect(backend.decisions[0].outcome).toBe("accepted");
  expect(backend.unhandledRequests).toEqual([]);
});

test("invalid credentials keep the user on the sign-in screen", async ({ page }) => {
  await installMockBackend(page);
  const login = new LoginPage(page);

  await login.open();
  await login.signIn("admin@example.test", "wrong-password");

  await expect(page.getByRole("alert")).toHaveText("Email or password is incorrect.");
  await expect(page.getByRole("textbox", { name: "Password" })).toHaveValue("");
  await expect(page.getByRole("heading", { name: "Sign in to your workspace" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Client onboarding" })).toHaveCount(0);
});

test("invited consultant accepts the invitation and joins the organization", async ({ page }) => {
  const backend = await installMockBackend(page, {
    pendingInvitations: [
      {
        id: "invitation-e2e-001",
        organization_id: "org-invited-001",
        organization_name: "Northstar Health",
        role: "consultant",
        expires_at: "2026-12-01T00:00:00Z",
      },
    ],
  });
  const login = new LoginPage(page);

  await login.open();
  await login.signIn("consultant@example.test");
  await expect(page.getByRole("heading", { name: "Waiting for your response" })).toBeVisible();

  await new OnboardingPage(page).acceptInvitation();

  await expect(page.getByRole("status")).toContainText("You joined the organization.");
  await expect(page.getByRole("heading", { level: 1, name: "Northstar Health" })).toBeVisible();
  expect(backend.acceptedInvitations).toEqual(["invitation-e2e-001"]);
  expect(backend.pendingInvitations).toHaveLength(0);
});

test("assessment validation blocks blank titles and reports an API failure", async ({ page }) => {
  const backend = await installMockBackend(page, {
    organizations: [seededOrganization],
    failAssessmentCreation: true,
  });
  const login = new LoginPage(page);

  await login.open();
  await login.signIn();

  const assessments = new AssessmentPage(page);
  await assessments.open();
  const title = page.getByRole("textbox", { name: "New assessment title" });
  const createButton = page.getByRole("button", { name: "Create assessment" });
  await title.fill("   ");
  await expect(createButton).toBeDisabled();
  expect(backend.assessmentCreateCount).toBe(0);

  await title.fill("Q4 identity review");
  await createButton.click();
  await expect(page.getByRole("alert")).toContainText("Assessment API is temporarily unavailable.");
  expect(backend.assessmentCreateCount).toBe(1);
  await expect(title).toHaveValue("Q4 identity review");
});

test("representative can see scope but cannot create an assessment", async ({ page }) => {
  const organization = {
    ...seededOrganization,
    id: "org-representative-001",
    role: "representative",
  };
  const assessment = {
    id: "assessment-existing-001",
    organization_id: organization.id,
    title: "Q3 baseline",
    framework_code: "NIST-CSF",
    framework_version: "2.0",
    kb_version: "demo-0.2",
    status: "in_progress",
    started_at: "2026-10-23T09:00:00Z",
  };
  const backend = await installMockBackend(page, {
    organizations: [organization],
    assessments: [assessment],
  });
  const login = new LoginPage(page);

  await login.open();
  await login.signIn("consultant@example.test");
  await new AssessmentPage(page).open();

  await expect(page.getByRole("heading", { name: "Q3 baseline" })).toBeVisible();
  await expect(
    page.getByRole("list", { name: "Controls in PR.AA" }).getByText("PR.AA-03"),
  ).toBeVisible();
  await expect(page.getByRole("textbox", { name: "New assessment title" })).toHaveCount(0);
  await expect(page.getByText(/An administrator or consultant creates assessments/)).toBeVisible();
  expect(backend.assessmentCreateCount).toBe(0);
});

test("evidence upload rejects unsupported files and displays parser failures", async ({ page }) => {
  const backend = await installMockBackend(page, {
    organizations: [seededOrganization],
    assessments: [seededAssessment],
    failEvidenceUpload: true,
  });
  const login = new LoginPage(page);

  await login.open();
  await login.signIn();
  const evidence = new EvidencePage(page);
  await evidence.open();

  await evidence.uploadFile("malware.exe", "not an allowed evidence type");
  await expect(evidence.section.getByRole("alert")).toContainText("Format not allowed.");
  expect(backend.evidenceUploadCount).toBe(0);

  await evidence.uploadFile(
    "access-policy.txt",
    "Access reviews happen every quarter.",
    "text/plain",
  );
  await expect(evidence.section.getByRole("alert")).toContainText(
    "Evidence parser is temporarily unavailable.",
  );
  expect(backend.evidenceUploadCount).toBe(1);
  expect(backend.uploadedEvidence).toHaveLength(0);
});
