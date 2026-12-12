import { beforeEach, describe, expect, it } from "vitest";
import {
  clearWorkspace,
  readAssessment,
  readWorkspace,
  saveAssessment,
  saveWorkspace,
} from "./workspaceSelection.js";

describe("workspace selection on refresh", () => {
  beforeEach(() => window.sessionStorage.clear());

  it("keeps selections per account and clears them on sign-out", () => {
    saveWorkspace("consultant", {
      view: "reports",
      organizationId: "org-1",
      interviewAssessmentId: "",
    });
    saveAssessment("consultant", "reports", "org-1", "assessment-2");
    expect(readWorkspace("consultant")?.view).toBe("reports");
    expect(readAssessment("consultant", "reports", "org-1")).toBe("assessment-2");
    expect(readWorkspace("representative")).toBeNull();
    expect(readAssessment("consultant", "reports", "org-2")).toBe("");
    clearWorkspace("consultant");
    expect(readWorkspace("consultant")).toBeNull();
    expect(readAssessment("consultant", "reports", "org-1")).toBe("");
  });

  it("ignores unknown or malformed stored workspaces", () => {
    window.sessionStorage.setItem(
      "agrc.workspace-selection:user",
      JSON.stringify({ view: "admin" }),
    );
    expect(readWorkspace("user")).toBeNull();
    window.sessionStorage.setItem("agrc.workspace-selection:user", "broken");
    expect(readWorkspace("user")).toBeNull();
  });
});
