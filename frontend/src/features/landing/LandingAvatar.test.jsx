import { act, fireEvent, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import LandingAvatar, { HEAD_POLYGON, HIT_POLYGON } from "./LandingAvatar.jsx";

function avatar(container) {
  return container.querySelector(".landing-avatar");
}

function mockReducedMotion(matches) {
  vi.stubGlobal("matchMedia", (query) => ({
    matches: query.includes("prefers-reduced-motion") && matches,
    media: query,
    addEventListener() {},
    removeEventListener() {},
  }));
}

describe("LandingAvatar", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.spyOn(Math, "random").mockReturnValue(0);
    mockReducedMotion(false);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("greets once with a smile and then returns to its resting face", () => {
    const { container } = render(<LandingAvatar />);
    expect(avatar(container)).toHaveAttribute("data-mood", "idle");

    act(() => vi.advanceTimersByTime(700));
    expect(avatar(container)).toHaveAttribute("data-mood", "smile");
    expect(avatar(container)).toHaveClass("is-greeting");
    expect(container.querySelector(".landing-avatar-smile")).toHaveClass("is-visible");

    act(() => vi.advanceTimersByTime(2400));
    expect(avatar(container)).toHaveAttribute("data-mood", "idle");
    expect(avatar(container)).not.toHaveClass("is-greeting");

    act(() => vi.advanceTimersByTime(20000));
    expect(avatar(container)).not.toHaveClass("is-greeting");
  });

  it("does not greet again when it scrolls out of view and back", () => {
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
    const { container } = render(<LandingAvatar />);

    act(() => report(true));
    act(() => vi.advanceTimersByTime(700));
    expect(avatar(container)).toHaveClass("is-greeting");
    act(() => vi.advanceTimersByTime(2400));
    act(() => report(false));
    act(() => report(true));
    act(() => vi.advanceTimersByTime(3000));
    expect(avatar(container)).not.toHaveClass("is-greeting");
  });

  it("stops smiling when it leaves the screen in the middle of the greeting", () => {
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
    const { container } = render(<LandingAvatar />);

    act(() => report(true));
    act(() => vi.advanceTimersByTime(700));
    expect(avatar(container)).toHaveClass("is-greeting");
    act(() => vi.advanceTimersByTime(1000));
    act(() => report(false));
    expect(avatar(container)).toHaveAttribute("data-mood", "idle");
    expect(avatar(container)).not.toHaveClass("is-greeting");
    act(() => report(true));
    act(() => vi.advanceTimersByTime(5000));
    expect(avatar(container)).not.toHaveClass("is-greeting");
  });

  it("uses the relaxed closed-eyes image for blinking and privacy", () => {
    const { container } = render(<LandingAvatar focus="password" />);
    const eyes = container.querySelector(".landing-avatar-eyes-closed");
    expect(eyes.getAttribute("src")).toMatch(/avatars\/interview-robot-eyes-closed\.webp$/);
    expect(eyes).toHaveClass("is-visible");
  });

  it("waits until it is on screen before greeting", () => {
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
    const { container } = render(<LandingAvatar />);

    act(() => vi.advanceTimersByTime(5000));
    expect(avatar(container)).not.toHaveClass("is-greeting");
    act(() => report(true));
    act(() => vi.advanceTimersByTime(700));
    expect(avatar(container)).toHaveClass("is-greeting");
  });

  it("blinks briefly while resting", () => {
    const { container } = render(<LandingAvatar />);
    const eyes = container.querySelector(".landing-avatar-eyes-closed");

    act(() => vi.advanceTimersByTime(3200));
    expect(eyes).toHaveClass("is-visible");
    act(() => vi.advanceTimersByTime(150));
    expect(eyes).not.toHaveClass("is-visible");
  });

  it("smiles at the email field and closes its eyes while the password is typed", () => {
    const { container, rerender } = render(<LandingAvatar focus="email" />);
    expect(avatar(container)).toHaveAttribute("data-mood", "smile");

    rerender(<LandingAvatar focus="password" />);
    expect(avatar(container)).toHaveAttribute("data-mood", "privacy");
    expect(container.querySelector(".landing-avatar-eyes-closed")).toHaveClass("is-visible");
    expect(container.querySelector(".landing-avatar-smile")).not.toHaveClass("is-visible");
  });

  it("smiles while the mouse is over the assistant itself", () => {
    const { container } = render(<LandingAvatar />);
    const hit = container.querySelector(".landing-avatar-hit");

    fireEvent.pointerEnter(hit, { pointerType: "mouse" });
    expect(avatar(container)).toHaveAttribute("data-mood", "smile");
    fireEvent.pointerLeave(hit, { pointerType: "mouse" });
    expect(avatar(container)).toHaveAttribute("data-mood", "idle");
  });

  it("reacts only to the assistant's outline, not the empty box around it", () => {
    const { container } = render(<LandingAvatar />);
    const hit = container.querySelector(".landing-avatar-hit");

    for (const [x, y] of HIT_POLYGON) {
      expect(hit.style.clipPath).toContain(`${x}% ${y}%`);
    }
    fireEvent.pointerEnter(avatar(container), { pointerType: "mouse" });
    expect(avatar(container)).toHaveAttribute("data-mood", "idle");
  });

  it("does not get stuck smiling after a tap on a touch screen", () => {
    const { container } = render(<LandingAvatar />);

    fireEvent.pointerEnter(container.querySelector(".landing-avatar-hit"), {
      pointerType: "touch",
    });

    expect(avatar(container)).toHaveAttribute("data-mood", "idle");
  });

  it("stops smiling as soon as the mouse leaves, even during the greeting", () => {
    const { container } = render(<LandingAvatar />);
    const hit = container.querySelector(".landing-avatar-hit");
    act(() => vi.advanceTimersByTime(700));
    fireEvent.pointerEnter(hit, { pointerType: "mouse" });
    expect(avatar(container)).toHaveAttribute("data-mood", "smile");

    fireEvent.pointerLeave(hit, { pointerType: "mouse" });

    expect(avatar(container)).toHaveAttribute("data-mood", "idle");
    expect(avatar(container)).not.toHaveClass("is-greeting");
  });

  it("stays still when the visitor prefers reduced motion", () => {
    mockReducedMotion(true);
    const { container } = render(<LandingAvatar />);

    for (let elapsed = 0; elapsed < 12000; elapsed += 100) {
      act(() => vi.advanceTimersByTime(100));
      expect(avatar(container)).toHaveAttribute("data-mood", "idle");
      expect(avatar(container)).not.toHaveClass("is-greeting");
      expect(container.querySelector(".landing-avatar-eyes-closed")).not.toHaveClass("is-visible");
    }
  });

  it("removes itself if the character image cannot be loaded", () => {
    const { container } = render(<LandingAvatar />);

    fireEvent.error(container.querySelector(".landing-avatar-body"));

    expect(avatar(container)).toBeNull();
  });

  it("cuts the head out of the body layer with the same outline it tilts", () => {
    const { container } = render(<LandingAvatar />);
    const head = container.querySelector(".landing-avatar-head");
    const body = container.querySelector(".landing-avatar-body");

    for (const [x, y] of HEAD_POLYGON) {
      expect(head.style.clipPath).toContain(`${x}% ${y}%`);
      expect(decodeURIComponent(body.style.maskImage)).toContain(`${x} ${y}`);
    }
  });
});
