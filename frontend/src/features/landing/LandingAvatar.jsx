import { useEffect, useRef, useState } from "react";

import { assetUrl } from "../../basePath.js";

// The head is a separate layer so it can tilt on its own. The same polygon is cut out of the
// body layer, so a tilted head never shows a second copy of itself underneath.
export const HEAD_POLYGON = [
  [16, 11],
  [94, 11],
  [94, 44],
  [80, 50],
  [66, 53],
  [50, 54],
  [40, 50],
  [34, 46],
  [27, 43],
  [16, 42],
];

// The assistant's outline (in % of the image), so hovering the empty space around it does nothing.
export const HIT_POLYGON = [
  [22, 14],
  [21, 37],
  [25, 45],
  [9, 49],
  [9, 57],
  [0, 67],
  [6, 76],
  [6, 92],
  [16, 98],
  [35, 92],
  [42, 100],
  [100, 100],
  [93, 64],
  [66, 54],
  [86, 40],
  [84, 16],
  [74, 22],
  [61, 15],
  [49, 14],
  [29, 22],
];
const hitClip = `polygon(${HIT_POLYGON.map(([x, y]) => `${x}% ${y}%`).join(", ")})`;

const headClip = `polygon(${HEAD_POLYGON.map(([x, y]) => `${x}% ${y}%`).join(", ")})`;
const bodyMask = `url("data:image/svg+xml,${encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" preserveAspectRatio="none"><path fill-rule="evenodd" d="M0 0H100V100H0Z M${HEAD_POLYGON.map(
    ([x, y]) => `${x} ${y}`,
  ).join(" L")}Z"/></svg>`,
)}")`;

const GREETING_DELAY_MS = 700;
const GREETING_MS = 2400;

function prefersReducedMotion() {
  return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

/**
 * The AGRC assistant next to the sign-in form. It greets once when it comes into view, smiles
 * while the visitor fills in their email address and closes its eyes while they type the
 * password. Decorative only: it is hidden from assistive technology.
 */
export default function LandingAvatar({ focus = null }) {
  const figureRef = useRef(null);
  const [greeting, setGreeting] = useState(false);
  const [blinking, setBlinking] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [visible, setVisible] = useState(false);
  const [imageFailed, setImageFailed] = useState(false);

  useEffect(() => {
    const figure = figureRef.current;
    if (!figure || typeof window.IntersectionObserver !== "function") {
      setVisible(true);
      return undefined;
    }
    const observer = new window.IntersectionObserver(([entry]) => setVisible(entry.isIntersecting));
    observer.observe(figure);
    return () => observer.disconnect();
  }, []);

  // One greeting per page view: a small head tilt towards the form and a smile.
  const greetedRef = useRef(false);
  useEffect(() => {
    if (!visible || greetedRef.current || prefersReducedMotion()) return undefined;
    greetedRef.current = true;
    let endTimer;
    let started = false;
    const startTimer = window.setTimeout(() => {
      started = true;
      setGreeting(true);
      endTimer = window.setTimeout(() => setGreeting(false), GREETING_MS);
    }, GREETING_DELAY_MS);
    return () => {
      window.clearTimeout(startTimer);
      window.clearTimeout(endTimer);
      // Leaving the screen mid-greeting must not leave the assistant smiling.
      if (started) setGreeting(false);
    };
  }, [visible]);

  // Natural blinking at irregular intervals, only while the avatar is on screen.
  useEffect(() => {
    if (!visible || prefersReducedMotion()) return undefined;
    let timer;
    let disposed = false;
    function schedule() {
      timer = window.setTimeout(
        () => {
          if (disposed) return;
          if (document.hidden) {
            schedule();
            return;
          }
          setBlinking(true);
          timer = window.setTimeout(() => {
            if (disposed) return;
            setBlinking(false);
            schedule();
          }, 150);
        },
        3200 + Math.random() * 3000,
      );
    }
    schedule();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
    };
  }, [visible]);

  if (imageFailed) return null;

  const mood =
    focus === "password" ? "privacy" : focus === "email" || greeting || hovered ? "smile" : "idle";
  const eyesClosed = mood === "privacy" || (mood === "idle" && blinking);

  return (
    <div
      ref={figureRef}
      className={`landing-avatar is-${mood} ${greeting ? "is-greeting" : ""} ${visible ? "is-in-view" : ""}`}
      aria-hidden="true"
      data-mood={mood}
    >
      <div className="landing-avatar-figure">
        <img
          className="landing-avatar-layer landing-avatar-body"
          style={{ WebkitMaskImage: bodyMask, maskImage: bodyMask }}
          src={assetUrl("avatars/interview-robot.webp")}
          alt=""
          width="760"
          height="1013"
          draggable="false"
          onError={() => setImageFailed(true)}
        />
        <div className="landing-avatar-head" style={{ clipPath: headClip }}>
          <img
            className="landing-avatar-layer"
            src={assetUrl("avatars/interview-robot.webp")}
            alt=""
            draggable="false"
          />
          <img
            className={`landing-avatar-layer landing-avatar-eyes-closed ${eyesClosed ? "is-visible" : ""}`}
            src={assetUrl("avatars/interview-robot-eyes-closed.webp")}
            alt=""
            draggable="false"
            decoding="async"
          />
          <img
            className={`landing-avatar-layer landing-avatar-smile ${mood === "smile" ? "is-visible" : ""}`}
            src={assetUrl("avatars/interview-robot-smile.webp")}
            alt=""
            draggable="false"
            decoding="async"
          />
        </div>
        <span className="landing-avatar-shield-glow" />
        <span
          className="landing-avatar-hit"
          style={{ clipPath: hitClip }}
          onPointerEnter={(event) => {
            // A tap on a touch screen has no "leave", so only a mouse makes the assistant smile.
            if (event.pointerType === "mouse") setHovered(true);
          }}
          onPointerLeave={() => {
            setHovered(false);
            setGreeting(false);
          }}
        />
      </div>
    </div>
  );
}
