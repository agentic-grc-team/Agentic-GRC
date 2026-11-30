import { fireEvent, render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import InterviewAvatar, { preloadInterviewAvatar } from "./InterviewAvatar.jsx";

describe("Interview avatar assets", () => {
  it("requests every pose before the first state change and only once per URL", () => {
    const OriginalImage = globalThis.Image;
    const requested = [];
    globalThis.Image = class {
      set src(value) {
        requested.push(value);
      }
      decode() {
        return Promise.resolve();
      }
    };
    try {
      preloadInterviewAvatar();
      preloadInterviewAvatar();
      expect(requested).toEqual([
        "/avatars/interview-robot.webp",
        "/avatars/interview-robot-blink.webp",
        "/avatars/interview-robot-thinking.webp",
        "/avatars/interview-robot-completed.webp",
        "/avatars/interview-office.webp",
      ]);
    } finally {
      globalThis.Image = OriginalImage;
    }
  });

  it("keeps the idle portrait visible until the thinking pose loads", () => {
    const { container, rerender } = render(<InterviewAvatar state="idle" />);
    const thinking = container.querySelector(".interview-avatar-thinking-pose");
    expect(thinking).toBeInTheDocument();
    rerender(<InterviewAvatar state="processing" />);
    expect(container.querySelector(".interview-avatar-portrait")).not.toHaveClass(
      "has-thinking-pose",
    );
    fireEvent.load(thinking);
    expect(container.querySelector(".interview-avatar-portrait")).toHaveClass("has-thinking-pose");
    expect(thinking).toHaveClass("is-visible");
  });

  it("shows the completed pose after it loads for success and completed states", () => {
    const { container, rerender } = render(<InterviewAvatar state="success" />);
    const completed = container.querySelector(".interview-avatar-completed-pose");
    expect(container.querySelector(".interview-avatar-portrait")).not.toHaveClass(
      "has-completed-pose",
    );
    fireEvent.load(completed);
    expect(container.querySelector(".interview-avatar-portrait")).toHaveClass("has-completed-pose");
    rerender(<InterviewAvatar state="typing" />);
    expect(container.querySelector(".interview-avatar-portrait")).not.toHaveClass(
      "has-completed-pose",
    );
    rerender(<InterviewAvatar state="completed" />);
    expect(completed).toHaveClass("is-visible");
  });
});
