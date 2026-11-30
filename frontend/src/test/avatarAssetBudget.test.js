import { statSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const asset = (name) => resolve(process.cwd(), "public", "avatars", name);

describe("interview avatar download size", () => {
  it("keeps the background and replacement poses within the first-load budget", () => {
    expect(statSync(asset("interview-office.webp")).size).toBeLessThan(500_000);
    for (const pose of [
      "interview-robot.webp",
      "interview-robot-blink.webp",
      "interview-robot-thinking.webp",
      "interview-robot-completed.webp",
    ]) {
      expect(statSync(asset(pose)).size).toBeLessThan(250_000);
    }
  });
});
