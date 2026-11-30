import { useEffect, useState } from "react";
import "./InterviewAvatar.css";
import { assetUrl } from "../../basePath.js";

const avatarImages = [
  "interview-robot.webp",
  "interview-robot-blink.webp",
  "interview-robot-thinking.webp",
  "interview-robot-completed.webp",
  "interview-office.webp",
];
const preloadedImages = new Map();

export function preloadInterviewAvatar() {
  for (const file of avatarImages) {
    const url = assetUrl(`avatars/${file}`);
    if (preloadedImages.has(url)) continue;
    const image = new Image();
    image.src = url;
    image.decode?.().catch(() => {});
    preloadedImages.set(url, image);
  }
}

export default function InterviewAvatar({ state }) {
  const [imageFailed, setImageFailed] = useState(false);
  const [blinking, setBlinking] = useState(false);
  const [blinkReady, setBlinkReady] = useState(false);
  const [thinkingReady, setThinkingReady] = useState(false);
  const [completedReady, setCompletedReady] = useState(false);

  useEffect(() => {
    if (!blinkReady || imageFailed) return;
    const motion = window.matchMedia?.("(prefers-reduced-motion: reduce)") || { matches: false };
    let timer;
    let disposed = false;

    function scheduleBlink() {
      timer = window.setTimeout(
        () => {
          if (disposed) return;
          if (document.hidden || motion.matches) {
            scheduleBlink();
            return;
          }
          setBlinking(true);
          timer = window.setTimeout(() => {
            if (disposed) return;
            setBlinking(false);
            scheduleBlink();
          }, 140);
        },
        3500 + Math.random() * 2500,
      );
    }

    scheduleBlink();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
    };
  }, [blinkReady, imageFailed]);

  const showThinkingPose = state === "processing" && thinkingReady;
  const showCompletedPose = (state === "success" || state === "completed") && completedReady;
  if (imageFailed) return null;

  return (
    <div className={`interview-avatar-figure interview-avatar-${state}`} aria-hidden="true">
      <div className="interview-avatar-backdrop">
        <img
          src={assetUrl("avatars/interview-office.webp")}
          alt=""
          draggable="false"
          decoding="async"
        />
      </div>

      <div
        className={`interview-avatar-portrait ${showThinkingPose ? "has-thinking-pose" : ""} ${showCompletedPose ? "has-completed-pose" : ""}`}
      >
        <img
          className="interview-avatar-base interview-avatar-body"
          onError={() => setImageFailed(true)}
          src={assetUrl("avatars/interview-robot.webp")}
          alt=""
          draggable="false"
        />
        <div className="interview-avatar-head-motion">
          <img
            className="interview-avatar-base"
            src={assetUrl("avatars/interview-robot.webp")}
            alt=""
            draggable="false"
          />
          <img
            className={`interview-avatar-face-layer interview-avatar-blink ${blinking && blinkReady ? "is-visible" : ""}`}
            src={assetUrl("avatars/interview-robot-blink.webp")}
            alt=""
            draggable="false"
            onLoad={() => setBlinkReady(true)}
            onError={() => setBlinkReady(false)}
          />
        </div>
        <img
          className={`interview-avatar-thinking-pose ${showThinkingPose ? "is-visible" : ""}`}
          src={assetUrl("avatars/interview-robot-thinking.webp")}
          alt=""
          draggable="false"
          decoding="async"
          onLoad={() => setThinkingReady(true)}
          onError={() => setThinkingReady(false)}
        />
        <img
          className={`interview-avatar-completed-pose ${showCompletedPose ? "is-visible" : ""}`}
          src={assetUrl("avatars/interview-robot-completed.webp")}
          alt=""
          draggable="false"
          decoding="async"
          onLoad={() => setCompletedReady(true)}
          onError={() => setCompletedReady(false)}
        />
      </div>
    </div>
  );
}
