import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { scrollDuration, smoothScrollTo, smoothScrollToElement } from "./smoothScroll.js";

let frames;
function runFrames(timestamps) {
  for (const timestamp of timestamps) {
    const pending = frames;
    frames = [];
    pending.forEach((callback) => callback(timestamp));
  }
}

function stubMotion(reduced) {
  vi.stubGlobal("matchMedia", (query) => ({
    matches: query.includes("prefers-reduced-motion") && reduced,
    media: query,
    addEventListener() {},
    removeEventListener() {},
  }));
}

describe("smoothScroll", () => {
  beforeEach(() => {
    frames = [];
    window.scrollY = 0;
    vi.stubGlobal("requestAnimationFrame", (callback) => {
      frames.push(callback);
      return frames.length;
    });
    vi.stubGlobal("cancelAnimationFrame", () => {
      frames = [];
    });
    vi.stubGlobal(
      "scrollTo",
      vi.fn((_, top) => {
        window.scrollY = top;
      }),
    );
    stubMotion(false);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    window.scrollY = 0;
  });

  it("eases to the target over several frames instead of jumping", () => {
    smoothScrollTo(1000);
    const duration = scrollDuration(1000);

    runFrames([0, duration * 0.25, duration * 0.5, duration * 0.75, duration]);

    const positions = window.scrollTo.mock.calls.map(([, top]) => top);
    expect(positions[0]).toBe(0);
    expect(positions.at(-1)).toBe(1000);
    expect(positions.slice(1, -1).every((top) => top > 0 && top < 1000)).toBe(true);
    expect(positions).toEqual([...positions].sort((a, b) => a - b));
    expect(frames).toHaveLength(0);
  });

  it("keeps the animation between 450 and 900 ms whatever the distance", () => {
    expect(scrollDuration(10)).toBe(450);
    expect(scrollDuration(-6000)).toBe(900);
    expect(scrollDuration(2000)).toBeGreaterThan(450);
  });

  it("jumps straight there when the visitor prefers reduced motion", () => {
    stubMotion(true);

    smoothScrollTo(800);

    expect(window.scrollTo).toHaveBeenCalledTimes(1);
    expect(window.scrollTo).toHaveBeenCalledWith(0, 800);
    expect(frames).toHaveLength(0);
  });

  it("hands control back as soon as the visitor scrolls themselves", () => {
    smoothScrollTo(1000);
    runFrames([0, 100]);
    const calls = window.scrollTo.mock.calls.length;

    window.dispatchEvent(new Event("wheel"));
    runFrames([200, 300]);

    expect(window.scrollTo.mock.calls).toHaveLength(calls);
  });

  it("lets a new scroll replace one that is still running", () => {
    smoothScrollTo(1000);
    runFrames([0]);
    const before = window.scrollTo.mock.calls.length;
    smoothScrollTo(200);
    runFrames([0, 500, 1000]);

    const after = window.scrollTo.mock.calls.slice(before).map(([, top]) => top);
    expect(after.every((top) => top <= 200)).toBe(true);
    expect(window.scrollY).toBe(200);
  });

  it("stops just below the sticky header or centres the element", () => {
    stubMotion(true);
    vi.stubGlobal("innerHeight", 900);
    window.scrollY = 100;
    const element = { getBoundingClientRect: () => ({ top: 700, height: 300 }) };

    smoothScrollToElement(element, { offset: 71 });
    expect(window.scrollTo).toHaveBeenLastCalledWith(0, 729);

    window.scrollY = 100;
    smoothScrollToElement(element, { block: "center" });
    expect(window.scrollTo).toHaveBeenLastCalledWith(0, 500);
  });
});
