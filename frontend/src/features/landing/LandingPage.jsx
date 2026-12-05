import { useEffect, useRef, useState } from "react";

import BrandLockup from "../../components/BrandLockup.jsx";
import { assetUrl } from "../../basePath.js";
import LandingAvatar from "./LandingAvatar.jsx";
import HeroTexture from "./HeroTexture.jsx";
import { smoothScrollToElement } from "./smoothScroll.js";

export const FEATURES = [
  {
    id: "scope",
    title: "Scope",
    heading: "Agree on what is assessed before the first question.",
    text: "A consultant opens an assessment for the client and sees exactly which NIST CSF 2.0 functions, categories and controls the interview will cover.",
    details: [
      "Controls grouped by function and category",
      "Framework, question set and status at a glance",
    ],
    image: "landing/scope.webp",
    alt: "Assessment scope screen listing NIST CSF 2.0 controls grouped by Govern, Identify and Protect.",
  },
  {
    id: "interview",
    title: "Interview",
    heading: "A conversation, not a questionnaire.",
    text: "The assistant asks one plain-language question at a time and follows up when an answer is vague, so nobody has to decode compliance jargon.",
    details: [
      "Follow-up questions when details are missing",
      "Progress across every question, resumable at any time",
    ],
    image: "landing/interview.webp",
    alt: "Interview screen with the AGRC assistant asking about access reviews and a follow-up question.",
  },
  {
    id: "evidence",
    title: "Evidence",
    heading: "Every answer, traced to its source.",
    text: "Uploaded policies are searched passage by passage. Reviewers see the exact page and section next to the interview statements it supports.",
    details: [
      "Matches stay suggestions until a consultant verifies them",
      "Interview statements kept apart from documentary evidence",
    ],
    image: "landing/evidence.webp",
    alt: "Evidence panel showing a policy passage on page 4, section 4.2 Authentication, matched to control PR.AA-03.",
  },
  {
    id: "report",
    title: "Review and report",
    heading: "Reviewed by experts. Signed for good.",
    text: "Consultants accept, edit or reject every AI result, with a written reason for any change. The final report is digitally signed and can be verified by anyone it is shared with.",
    details: ["Gaps ranked by priority and risk", "PDF report with a verification link"],
    image: "landing/report.webp",
    alt: "Report screen with a digitally signed version, control counts and a compliance summary.",
  },
];

const WORKSPACE_SECTIONS = [
  { label: "Client onboarding", icon: "⌂" },
  { label: "Assessments", icon: "◇" },
  { label: "Interview", icon: "✎" },
  { label: "Expert reviews", icon: "✓" },
  { label: "Reports", icon: "▤" },
];

export const ROLES = [
  {
    id: "administrator",
    title: "Administrator",
    text: "Sets up client organizations and invites the people who take part.",
    sections: WORKSPACE_SECTIONS.map((section) => section.label),
  },
  {
    id: "consultant",
    title: "Consultant",
    text: "Creates assessments, reviews every AI result and issues the signed report.",
    sections: WORKSPACE_SECTIONS.map((section) => section.label),
  },
  {
    id: "representative",
    title: "Representative",
    text: "Answers the interview, uploads evidence and follows the assessment's progress.",
    sections: ["Assessments", "Interview", "Reports"],
  },
];

function useScrollReveal(rootRef) {
  useEffect(() => {
    const root = rootRef.current;
    const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (!root || reducedMotion || typeof window.IntersectionObserver !== "function") {
      return undefined;
    }
    const observer = new window.IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-revealed");
            observer.unobserve(entry.target);
          }
        }
      },
      { rootMargin: "0px 0px -10% 0px" },
    );
    root.querySelectorAll("[data-reveal]").forEach((target) => observer.observe(target));
    root.classList.add("has-reveal");
    return () => {
      observer.disconnect();
      root.classList.remove("has-reveal");
    };
  }, [rootRef]);
}

function stickyHeaderHeight() {
  return document.querySelector(".landing-header")?.getBoundingClientRect().height ?? 0;
}

// In-page links glide to their section instead of jumping, then move keyboard focus there so
// the next Tab continues from the section the visitor chose.
function scrollToSection(event) {
  const target = document.getElementById(event.currentTarget.hash.slice(1));
  if (!target) return;
  event.preventDefault();
  smoothScrollToElement(target, { offset: stickyHeaderHeight() });
  target.focus({ preventScroll: true });
}

// Always glide back to the form; focus the email field only when it can be used (it is disabled
// while sign-in is not configured or not available).
function focusSignIn(event) {
  const signIn = document.getElementById("landing-sign-in");
  if (!signIn) return;
  event.preventDefault();
  smoothScrollToElement(signIn, { block: "center" });
  signIn.querySelector("input:not(:disabled)")?.focus({ preventScroll: true });
}

// The sticky header gets its background only once the page has scrolled.
function useScrolled() {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const update = () => setScrolled(window.scrollY > 8);
    update();
    window.addEventListener("scroll", update, { passive: true });
    return () => window.removeEventListener("scroll", update);
  }, []);
  return scrolled;
}

function focusedField(target) {
  if (!(target instanceof HTMLInputElement)) return null;
  if (target.type === "email") return "email";
  if (target.id === "login-password") return "password";
  return null;
}

export default function LandingPage({ children }) {
  const rootRef = useRef(null);
  const [signInFocus, setSignInFocus] = useState(null);
  const scrolled = useScrolled();
  useScrollReveal(rootRef);

  return (
    <div className="landing" ref={rootRef}>
      <header className={`landing-header ${scrolled ? "is-scrolled" : ""}`}>
        <div className="landing-header-inner">
          <BrandLockup />
          <nav className="landing-nav" aria-label="Landing page">
            <a href="#landing-how" onClick={scrollToSection}>
              How it works
            </a>
            <a href="#landing-roles" onClick={scrollToSection}>
              Roles
            </a>
          </nav>
        </div>
      </header>

      <main className="landing-main">
        <section className="landing-hero" aria-labelledby="landing-title">
          <HeroTexture />
          <div className="landing-copy">
            <p className="eyebrow landing-eyebrow">NIST CSF 2.0 GAP ASSESSMENTS</p>
            <h1 id="landing-title">
              Security assessments, <span>run as a conversation.</span>
            </h1>
            <p className="landing-lead">
              Agentic GRC interviews your team in plain language, links every answer to your own
              evidence and turns the results into an expert-reviewed, digitally signed report.
            </p>
          </div>
          <div
            className="landing-signin"
            id="landing-sign-in"
            onFocus={(event) => setSignInFocus(focusedField(event.target))}
            onBlur={() => setSignInFocus(null)}
          >
            {children}
          </div>
          <LandingAvatar focus={signInFocus} />
        </section>

        <section
          className="landing-how"
          id="landing-how"
          aria-labelledby="landing-how-title"
          tabIndex={-1}
        >
          <header className="landing-section-header" data-reveal>
            <p className="eyebrow">HOW AN ASSESSMENT WORKS</p>
            <h2 id="landing-how-title">From the first question to a signed report.</h2>
          </header>
          <ol className="landing-features">
            {FEATURES.map((feature, index) => (
              <li className="landing-feature" key={feature.id} data-reveal>
                <div className="landing-feature-copy">
                  <p className="landing-feature-index">
                    <span aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
                    {feature.title}
                  </p>
                  <h3>{feature.heading}</h3>
                  <p>{feature.text}</p>
                  <ul>
                    {feature.details.map((detail) => (
                      <li key={detail}>{detail}</li>
                    ))}
                  </ul>
                </div>
                <figure className="landing-shot">
                  <img
                    src={assetUrl(feature.image)}
                    alt={feature.alt}
                    width="1440"
                    height="1152"
                    loading="lazy"
                    decoding="async"
                  />
                  <figcaption>Sample organization</figcaption>
                </figure>
              </li>
            ))}
          </ol>
        </section>

        <section
          className="landing-roles"
          id="landing-roles"
          aria-labelledby="landing-roles-title"
          tabIndex={-1}
        >
          <header className="landing-section-header" data-reveal>
            <p className="eyebrow">ONE ASSESSMENT, THREE ROLES</p>
            <h2 id="landing-roles-title">Everyone works in one place, from their own view.</h2>
            <p>
              Each role sees only the parts of the workspace it needs, and the workspace takes on
              the role's colour, so it is always clear whose view you are in.
            </p>
          </header>
          <ul className="landing-role-list">
            {ROLES.map((role) => (
              <li className={`landing-role is-${role.id}`} key={role.id} data-reveal>
                <h3>{role.title}</h3>
                <p>{role.text}</p>
                <ul className="landing-role-sections" aria-label={`${role.title} workspace`}>
                  {WORKSPACE_SECTIONS.map((section) => {
                    const included = role.sections.includes(section.label);
                    return (
                      <li key={section.label} className={included ? "is-included" : "is-excluded"}>
                        <span className="landing-role-icon" aria-hidden="true">
                          {section.icon}
                        </span>
                        {section.label}
                        {!included && <span className="sr-only"> (not available)</span>}
                      </li>
                    );
                  })}
                </ul>
              </li>
            ))}
          </ul>
        </section>

        <section className="landing-closing" aria-labelledby="landing-closing-title" data-reveal>
          <div>
            <h2 id="landing-closing-title">Have an invitation?</h2>
            <p>Sign in with the email address your organization administrator invited.</p>
          </div>
          <a className="primary-button" href="#landing-sign-in" onClick={focusSignIn}>
            Go to sign in
          </a>
        </section>
      </main>

      <footer className="landing-footer">
        <div className="landing-footer-brand">
          <BrandLockup />
          <p>
            Gap assessments against the NIST Cybersecurity Framework 2.0, from the first interview
            question to a signed report.
          </p>
        </div>
        <nav className="landing-footer-nav" aria-label="Footer">
          <a href="#landing-how" onClick={scrollToSection}>
            How it works
          </a>
          <a href="#landing-roles" onClick={scrollToSection}>
            Roles
          </a>
          <a href="#landing-sign-in" onClick={focusSignIn}>
            Sign in
          </a>
        </nav>
        <p className="landing-footer-meta">Agentic GRC · NIST CSF 2.0</p>
      </footer>
    </div>
  );
}
