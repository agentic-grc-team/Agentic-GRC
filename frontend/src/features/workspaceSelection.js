const PREFIX = "agrc.workspace-selection:";
const VIEWS = new Set(["organizations", "assessments", "interview", "expert-reviews", "reports"]);

function storage() {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function readWorkspace(userId) {
  if (!userId) return null;
  try {
    const saved = JSON.parse(storage()?.getItem(`${PREFIX}${userId}`) || "null");
    if (!saved || !VIEWS.has(saved.view)) return null;
    return {
      view: saved.view,
      organizationId: typeof saved.organizationId === "string" ? saved.organizationId : "",
      interviewAssessmentId:
        typeof saved.interviewAssessmentId === "string" ? saved.interviewAssessmentId : "",
    };
  } catch {
    return null;
  }
}

export function saveWorkspace(userId, selection) {
  if (!userId) return;
  try {
    storage()?.setItem(`${PREFIX}${userId}`, JSON.stringify(selection));
  } catch {
    // Storage may be unavailable. Navigation still works for this page load.
  }
}

export function clearWorkspace(userId) {
  if (!userId) return;
  try {
    const area = storage();
    if (!area) return;
    const prefix = `${PREFIX}${userId}`;
    for (let index = area.length - 1; index >= 0; index -= 1) {
      const key = area.key(index);
      if (key === prefix || key?.startsWith(`${prefix}:`)) area.removeItem(key);
    }
  } catch {
    // An unavailable storage area has nothing to clear.
  }
}

export function readAssessment(userId, view, organizationId) {
  if (!userId || !organizationId) return "";
  try {
    return storage()?.getItem(`${PREFIX}${userId}:${view}:${organizationId}`) || "";
  } catch {
    return "";
  }
}

export function saveAssessment(userId, view, organizationId, assessmentId) {
  if (!userId || !organizationId) return;
  try {
    const key = `${PREFIX}${userId}:${view}:${organizationId}`;
    if (assessmentId) storage()?.setItem(key, assessmentId);
    else storage()?.removeItem(key);
  } catch {
    // Keep the current in-memory selection.
  }
}
