import { statSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { FEATURES } from "../features/landing/LandingPage.jsx";

describe("landing page screenshot download size", () => {
  it("ships every screenshot the page references within the budget", () => {
    for (const feature of FEATURES) {
      const file = resolve(process.cwd(), "public", feature.image);
      expect(statSync(file).size).toBeLessThan(150_000);
    }
  });

  it("keeps the smiling face overlay of the sign-in assistant small", () => {
    const file = resolve(process.cwd(), "public", "avatars", "interview-robot-smile.webp");
    expect(statSync(file).size).toBeLessThan(40_000);
  });
});
