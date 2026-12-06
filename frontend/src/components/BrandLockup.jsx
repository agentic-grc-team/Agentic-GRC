import { toBrowserPath } from "../basePath.js";

export default function BrandLockup({ className = "" }) {
  return (
    <a
      className={`brand-lockup ${className}`.trim()}
      href={toBrowserPath("/")}
      aria-label="Agentic GRC home"
    >
      <span className="brand-mark" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      <span className="brand-name">
        AGENTIC<span>GRC</span>
        <small>RISK INTELLIGENCE</small>
      </span>
    </a>
  );
}
