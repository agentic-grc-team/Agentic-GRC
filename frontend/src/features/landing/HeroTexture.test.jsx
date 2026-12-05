import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import HeroTexture, {
  DECODE_MS,
  FIRST_SPAWN_MS,
  LIFE_MS,
  SLOT_COUNT,
  SPAWN_MS,
  STATIC_COUNT,
  findSpot,
} from "./HeroTexture.jsx";
import { CSF_SUBCATEGORIES } from "./csfSubcategories.js";

const BOX = { left: 0, top: 0, right: 1000, bottom: 800, width: 1000, height: 800 };
const ROBOT = { left: 300, right: 700, top: 100, bottom: 800, width: 400, height: 700 };
const FAR_AWAY = { left: -5000, right: -4900, top: -5000, bottom: -4900, width: 100, height: 100 };

function randomSequence(values) {
  const queue = [...values];
  return vi.spyOn(Math, "random").mockImplementation(() => (queue.length ? queue.shift() : 0));
}

// A deterministic spread of numbers in [0, 1) so spots land all over the hero.
function seededRandom(seed = 7) {
  let state = seed;
  return vi.spyOn(Math, "random").mockImplementation(() => {
    state = (state * 1103515245 + 12345) % 2147483648;
    return state / 2147483648;
  });
}

// Layout is stubbed on the prototype so it is already in place when the effect first runs.
function stubLayout({ text = FAR_AWAY } = {}) {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function box() {
    const area = this.classList.contains("landing-hero-texture")
      ? BOX
      : this.classList.contains("landing-avatar")
        ? ROBOT
        : this.tagName === "H1"
          ? text
          : FAR_AWAY;
    return { x: area.left, y: area.top, ...area };
  });
  vi.spyOn(HTMLElement.prototype, "offsetParent", "get").mockReturnValue(document.body);
}

function renderTexture(options) {
  stubLayout(options);
  const view = render(
    <section className="landing-hero">
      <HeroTexture />
      <div className="landing-copy">
        <h1>Headline</h1>
      </div>
      <div className="landing-avatar" />
    </section>,
  );
  const texture = view.container.querySelector(".landing-hero-texture");
  return { ...view, texture, slots: [...texture.querySelectorAll("span")] };
}

function hideTexture() {
  vi.spyOn(HTMLElement.prototype, "offsetParent", "get").mockReturnValue(null);
}

function showing(texture) {
  return [...texture.querySelectorAll("span.is-showing")];
}

function stubMotion(reduced) {
  vi.stubGlobal("matchMedia", (query) => ({
    matches: query.includes("prefers-reduced-motion") && reduced,
    media: query,
    addEventListener() {},
    removeEventListener() {},
  }));
}

describe("findSpot", () => {
  afterEach(() => vi.restoreAllMocks());
  const layout = { box: BOX, robot: ROBOT, textBlocks: [], taken: [] };

  it("places an ID beside the assistant", () => {
    randomSequence([0.25, 0.3]);
    expect(findSpot(layout)).toEqual({ x: 250, y: 240 });
  });

  it("skips spots the assistant's body would cover", () => {
    randomSequence([0.5, 0.6, 0.25, 0.3]);
    expect(findSpot(layout)).toEqual({ x: 250, y: 240 });
  });

  it("skips spots next to the headline, the lead or the form", () => {
    randomSequence([0.25, 0.3, 0.8, 0.3]);
    const text = { left: 0, right: 200, top: 200, bottom: 280 };
    expect(findSpot({ ...layout, textBlocks: [text] })).toEqual({ x: 800, y: 240 });
  });

  it("skips spots on top of an ID that is already showing", () => {
    randomSequence([0.25, 0.3, 0.8, 0.3]);
    expect(findSpot({ ...layout, taken: [{ x: 260, y: 250 }] })).toEqual({ x: 800, y: 240 });
  });

  it("keeps the whole ID on screen next to the edge of a narrow phone", () => {
    const robot = { left: 0, right: 400, top: 100, bottom: 800, width: 400, height: 700 };
    randomSequence([0.02, 0.3, 0.07, 0.3]);
    expect(findSpot({ ...layout, robot })).toEqual({ x: 70, y: 240 });
  });

  it("skips spots far from the assistant and gives up when nothing fits", () => {
    randomSequence(Array.from({ length: 48 }, (_, index) => (index % 2 ? 0.5 : 0.9)));
    expect(findSpot(layout)).toBeNull();
  });
});

describe("HeroTexture", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    seededRandom();
    stubMotion(false);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("starts empty and stays hidden from assistive technology", () => {
    const { texture, slots } = renderTexture();

    expect(texture).toHaveAttribute("aria-hidden", "true");
    expect(slots).toHaveLength(SLOT_COUNT);
    expect(slots.every((slot) => slot.textContent === "")).toBe(true);
  });

  it("brings in an ID that decodes, stays for a while and disappears", () => {
    const { texture } = renderTexture();

    act(() => vi.advanceTimersByTime(FIRST_SPAWN_MS));
    hideTexture(); // no new IDs, so this one can be followed to the end
    const [slot] = showing(texture);
    const code = slot.dataset.code;
    expect(CSF_SUBCATEGORIES).toContain(code);
    expect(slot.textContent).toMatch(/^[A-Z]{2}\.[A-Z]{2}-\d{2}$/);
    expect(slot.style.left).toMatch(/px$/);

    expect(slot.style.animationDuration).toBe(`${LIFE_MS}ms`);

    act(() => vi.advanceTimersByTime(DECODE_MS - 1));
    expect(slot.textContent).not.toBe("");
    act(() => vi.advanceTimersByTime(1));
    expect(slot.textContent).toBe(code);

    act(() => vi.advanceTimersByTime(LIFE_MS - DECODE_MS - 1));
    expect(slot).toHaveClass("is-showing");
    act(() => vi.advanceTimersByTime(1));
    expect(slot).not.toHaveClass("is-showing");

    expect(slot.textContent).toBe("");
    expect(LIFE_MS).toBeGreaterThanOrEqual(8000);
    expect(DECODE_MS).toBeGreaterThanOrEqual(1000);
  });

  it("shows at most three IDs at a time so each one can be read", () => {
    const { texture } = renderTexture();
    let most = 0;

    for (let elapsed = 0; elapsed < 40000; elapsed += 100) {
      act(() => vi.advanceTimersByTime(100));
      most = Math.max(most, showing(texture).length);
    }

    expect(most).toBe(3);
    // Slots are reused: new IDs keep appearing long after the first ones have gone.
    expect(showing(texture).length).toBeGreaterThan(0);
  });

  it("keeps IDs that are showing at the same time apart", () => {
    const { texture } = renderTexture();
    act(() => vi.advanceTimersByTime(SPAWN_MS * 6));
    const spots = showing(texture).map((slot) => ({
      x: parseFloat(slot.style.left),
      y: parseFloat(slot.style.top),
    }));

    spots.forEach((a, i) =>
      spots.slice(i + 1).forEach((b) => {
        expect(Math.abs(a.x - b.x) >= 150 || Math.abs(a.y - b.y) >= 46).toBe(true);
      }),
    );
  });

  it("adds nothing while the texture is not displayed", () => {
    const { texture } = renderTexture();
    hideTexture();

    act(() => vi.advanceTimersByTime(SPAWN_MS * 5));

    expect(showing(texture)).toHaveLength(0);
  });

  it("adds nothing while scrolled out of view", () => {
    let report;
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(callback) {
          report = (isIntersecting) => callback([{ isIntersecting }]);
        }
        observe() {}
        disconnect() {}
      },
    );
    const { texture } = renderTexture();

    act(() => vi.advanceTimersByTime(SPAWN_MS * 5));
    expect(showing(texture)).toHaveLength(0);

    act(() => report(true));
    act(() => vi.advanceTimersByTime(SPAWN_MS));
    expect(showing(texture)).toHaveLength(1);
  });

  it("shows a few still, faint IDs when the visitor prefers reduced motion", () => {
    stubMotion(true);
    const { texture } = renderTexture();
    const still = [...texture.querySelectorAll("span.is-static")];
    const before = still.map((slot) => slot.textContent);

    act(() => vi.advanceTimersByTime(SPAWN_MS * 10));

    expect(still).toHaveLength(STATIC_COUNT);
    expect(before.every((code) => CSF_SUBCATEGORIES.includes(code))).toBe(true);
    expect(still.map((slot) => slot.textContent)).toEqual(before);
    expect(showing(texture)).toHaveLength(0);
  });

  it("clears everything when it is removed mid-animation", () => {
    const { texture, slots, unmount } = renderTexture();
    act(() => vi.advanceTimersByTime(SPAWN_MS * 3));
    expect(showing(texture).length).toBeGreaterThan(0);

    unmount();

    expect(slots.every((slot) => slot.textContent === "")).toBe(true);
    expect(slots.some((slot) => slot.classList.contains("is-showing"))).toBe(false);
  });
});
