// Our own eased scroll instead of `scrollIntoView({ behavior: "smooth" })`: Chrome can turn its
// built-in smooth scrolling off through browser or system settings, which makes the in-page
// links jump. Visitors who ask for reduced motion still get an instant jump.

const MIN_MS = 450;
const MAX_MS = 900;
const INTERRUPTING_EVENTS = ["wheel", "touchstart", "keydown", "mousedown"];

export function prefersReducedMotion() {
  return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

export function scrollDuration(distance) {
  return Math.min(MAX_MS, Math.max(MIN_MS, 350 + Math.abs(distance) * 0.12));
}

function easeInOutCubic(t) {
  return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
}

let cancelCurrent = null;

export function smoothScrollTo(top) {
  cancelCurrent?.();
  const target = Math.max(0, Math.round(top));
  const start = window.scrollY;
  const distance = target - start;
  if (distance === 0) return;
  if (prefersReducedMotion() || typeof window.requestAnimationFrame !== "function") {
    window.scrollTo(0, target);
    return;
  }

  const duration = scrollDuration(distance);
  let startedAt = null;
  let frame = null;

  // The visitor takes over as soon as they scroll, tap or press a key themselves.
  function stop() {
    if (frame !== null) window.cancelAnimationFrame?.(frame);
    INTERRUPTING_EVENTS.forEach((type) => window.removeEventListener(type, stop));
    if (cancelCurrent === stop) cancelCurrent = null;
  }

  function step(timestamp) {
    if (startedAt === null) startedAt = timestamp;
    const progress = Math.min(1, (timestamp - startedAt) / duration);
    window.scrollTo(0, Math.round(start + distance * easeInOutCubic(progress)));
    if (progress < 1) {
      frame = window.requestAnimationFrame(step);
    } else {
      frame = null;
      stop();
    }
  }

  INTERRUPTING_EVENTS.forEach((type) => window.addEventListener(type, stop, { passive: true }));
  cancelCurrent = stop;
  frame = window.requestAnimationFrame(step);
}

// Scroll so the element sits just below the sticky header, or in the middle of the screen.
export function smoothScrollToElement(element, { block = "start", offset = 0 } = {}) {
  const rect = element.getBoundingClientRect();
  const top =
    block === "center"
      ? window.scrollY + rect.top - (window.innerHeight - rect.height) / 2
      : window.scrollY + rect.top - offset;
  smoothScrollTo(top);
}
