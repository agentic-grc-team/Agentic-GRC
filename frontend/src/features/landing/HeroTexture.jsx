import { memo, useEffect, useRef } from "react";

import { CSF_SUBCATEGORIES } from "./csfSubcategories.js";

// Few and slow enough that every ID can be read: at most three at a time, each decoding for about
// a second and staying on screen for nine.
export const SLOT_COUNT = 3;
export const FIRST_SPAWN_MS = 500;
export const SPAWN_MS = 3000;
export const LIFE_MS = 9000;
export const STATIC_COUNT = 3;
const SCRAMBLE_STEPS = 14;
const SCRAMBLE_STEP_MS = 80;
export const DECODE_MS = SCRAMBLE_STEPS * SCRAMBLE_STEP_MS;
const PLACEMENT_ATTEMPTS = 24;
const MIN_GAP_X = 150;
const MIN_GAP_Y = 46;
const EDGE_X = 56;
const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const DIGITS = "0123456789";

function scrambled(code) {
  return code
    .replace(/[A-Z]/g, () => LETTERS[Math.floor(Math.random() * LETTERS.length)])
    .replace(/\d/g, () => DIGITS[Math.floor(Math.random() * DIGITS.length)]);
}

function randomCode() {
  return CSF_SUBCATEGORIES[Math.floor(Math.random() * CSF_SUBCATEGORIES.length)];
}

// A free spot for a new ID, in page coordinates: around and behind the assistant, never next to
// the headline, the lead or the form, not where the assistant's body hides it, and not on top of
// an ID that is already showing.
export function findSpot({ box, robot, textBlocks, taken }) {
  for (let attempt = 0; attempt < PLACEMENT_ATTEMPTS; attempt += 1) {
    const x = box.left + Math.random() * box.width;
    const y = box.top + Math.random() * box.height;
    const centreX = robot ? robot.left + robot.width / 2 : box.left + box.width * 0.58;
    const centreY = robot ? robot.top + robot.height * 0.45 : box.top + box.height / 2;
    const reachX = robot ? robot.width * 0.95 : box.width / 2;
    const reachY = robot ? robot.height * 0.7 : box.height / 2;
    if (((x - centreX) / reachX) ** 2 + ((y - centreY) / reachY) ** 2 > 1) continue;
    if (y < box.top + 24 || y > box.bottom - 24) continue;
    // Keep the whole ID on screen, even on a narrow phone.
    if (x < box.left + EDGE_X || x > box.right - EDGE_X) continue;
    if (textBlocks.some((t) => x < t.right + 110 && y > t.top - 30 && y < t.bottom + 30)) continue;
    if (
      robot &&
      x > robot.left + robot.width * 0.3 &&
      x < robot.right - robot.width * 0.3 &&
      y > robot.top + robot.height * 0.28
    ) {
      continue;
    }
    if (
      taken.some((spot) => Math.abs(spot.x - x) < MIN_GAP_X && Math.abs(spot.y - y) < MIN_GAP_Y)
    ) {
      continue;
    }
    return { x, y };
  }
  return null;
}

/**
 * A few NIST CSF 2.0 subcategory IDs appear around and behind the assistant, decode, glow while
 * drifting upwards and fade out, as if those controls were being checked. Nothing is shown
 * between them. Decorative only; on every screen size, including phones.
 */
function HeroTexture() {
  const containerRef = useRef(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return undefined;
    const slots = [...container.querySelectorAll("span")];
    const busy = new Map();
    const timers = new Set();
    const reducedMotion = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);

    function later(callback, ms) {
      const timer = window.setTimeout(() => {
        timers.delete(timer);
        callback();
      }, ms);
      timers.add(timer);
    }

    function layout() {
      const hero = container.parentElement;
      return {
        box: container.getBoundingClientRect(),
        robot: hero?.querySelector(".landing-avatar")?.getBoundingClientRect(),
        textBlocks: hero
          ? [...hero.querySelectorAll(".landing-copy h1, .landing-lead, .landing-signin")].map(
              (block) => block.getBoundingClientRect(),
            )
          : [],
        taken: [...busy.values()],
      };
    }

    function place(slot, spot, box, code) {
      slot.dataset.code = code;
      slot.style.left = `${spot.x - box.left}px`;
      slot.style.top = `${spot.y - box.top}px`;
    }

    function show(slot) {
      const current = layout();
      const spot = findSpot(current);
      if (!spot) return;
      const code = randomCode();
      place(slot, spot, current.box, code);
      busy.set(slot, spot);
      slot.textContent = scrambled(code);
      slot.style.animationDuration = `${LIFE_MS}ms`;
      slot.classList.remove("is-showing");
      void slot.offsetWidth; // restart the CSS animation for a reused slot
      slot.classList.add("is-showing");
      for (let step = 1; step < SCRAMBLE_STEPS; step += 1) {
        later(() => {
          slot.textContent = scrambled(code);
        }, step * SCRAMBLE_STEP_MS);
      }
      later(() => {
        slot.textContent = code;
      }, SCRAMBLE_STEPS * SCRAMBLE_STEP_MS);
      later(() => {
        slot.classList.remove("is-showing");
        slot.textContent = "";
        busy.delete(slot);
      }, LIFE_MS);
    }

    if (reducedMotion) {
      // No motion: a few calm, faint IDs placed once.
      const current = layout();
      if (container.offsetParent !== null) {
        for (const slot of slots.slice(0, STATIC_COUNT)) {
          const spot = findSpot({ ...current, taken: [...busy.values()] });
          if (!spot) break;
          const code = randomCode();
          place(slot, spot, current.box, code);
          busy.set(slot, spot);
          slot.textContent = code;
          slot.classList.add("is-static");
        }
      }
      return () => {
        for (const slot of slots) {
          slot.textContent = "";
          slot.classList.remove("is-static");
        }
      };
    }

    let inView = typeof window.IntersectionObserver !== "function";
    const observer =
      typeof window.IntersectionObserver === "function"
        ? new window.IntersectionObserver(([entry]) => {
            inView = entry.isIntersecting;
          })
        : null;
    observer?.observe(container);

    function spawn() {
      // Not displayed, scrolled away or in a background tab: add nothing new.
      if (!inView || document.hidden || container.offsetParent === null) return;
      const free = slots.find((slot) => !busy.has(slot));
      if (free) show(free);
    }
    later(spawn, FIRST_SPAWN_MS);
    const interval = window.setInterval(spawn, SPAWN_MS);

    return () => {
      window.clearInterval(interval);
      timers.forEach((timer) => window.clearTimeout(timer));
      observer?.disconnect();
      for (const slot of slots) {
        slot.textContent = "";
        slot.classList.remove("is-showing");
      }
    };
  }, []);

  return (
    <div className="landing-hero-texture" ref={containerRef} aria-hidden="true">
      {Array.from({ length: SLOT_COUNT }, (_, index) => (
        <span key={index} />
      ))}
    </div>
  );
}

export default memo(HeroTexture);
