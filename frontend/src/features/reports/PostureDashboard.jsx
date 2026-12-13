import { useEffect, useRef, useState } from "react";

import { getPostureTrend } from "./api.js";
import "./PostureDashboard.css";

const FUNCTION_NAMES = {
  GV: "Govern",
  ID: "Identify",
  PR: "Protect",
  DE: "Detect",
  RS: "Respond",
  RC: "Recover",
};

const MAX_LEVEL = 5;

function formatNumber(value, digits = 2) {
  return value === null || value === undefined ? "—" : value.toFixed(digits);
}

function formatPct(value) {
  return value === null || value === undefined ? "Not available" : `${value.toFixed(1)}%`;
}

function formatDate(value) {
  if (!value) return "In progress";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toISOString().slice(0, 10);
}

// Grouped bars: average current and target maturity per CSF function, on the 0-5 scale.
function FunctionChart({ rows }) {
  const width = 560;
  const height = 200;
  const top = 12;
  const bottom = 28;
  const left = 28;
  const plotHeight = height - top - bottom;
  const groupWidth = (width - left) / rows.length;
  const barWidth = Math.min(28, groupWidth / 3);
  const y = (value) => top + plotHeight - ((value ?? 0) / MAX_LEVEL) * plotHeight;
  const summary = rows
    .map(
      (row) =>
        `${FUNCTION_NAMES[row.function] || row.function}: current ${formatNumber(row.average_current)}, target ${formatNumber(row.average_target)}`,
    )
    .join("; ");

  return (
    <svg
      className="posture-chart"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={`Average maturity by CSF function. ${summary}.`}
    >
      {[0, 1, 2, 3, 4, 5].map((level) => (
        <g key={level}>
          <line className="posture-grid" x1={left} x2={width} y1={y(level)} y2={y(level)} />
          <text className="posture-axis" x={left - 8} y={y(level) + 3} textAnchor="end">
            {level}
          </text>
        </g>
      ))}
      {rows.map((row, index) => {
        const center = left + groupWidth * index + groupWidth / 2;
        return (
          <g key={row.function}>
            <rect
              className="posture-bar posture-bar--current"
              x={center - barWidth - 1}
              y={y(row.average_current)}
              width={barWidth}
              height={top + plotHeight - y(row.average_current)}
            />
            <rect
              className="posture-bar posture-bar--target"
              x={center + 1}
              y={y(row.average_target)}
              width={barWidth}
              height={top + plotHeight - y(row.average_target)}
            />
            <text className="posture-axis" x={center} y={height - 10} textAnchor="middle">
              {FUNCTION_NAMES[row.function] || row.function}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

// Compliance of each assessment, oldest first, the current one last.
function TrendChart({ points }) {
  const width = 560;
  const height = 160;
  const top = 12;
  const bottom = 28;
  const left = 36;
  const right = 16;
  const plotHeight = height - top - bottom;
  const step = points.length > 1 ? (width - left - right) / (points.length - 1) : 0;
  const x = (index) => left + step * index;
  const y = (pct) => top + plotHeight - (pct / 100) * plotHeight;
  const known = points
    .map((point, index) => ({ point, index }))
    .filter(({ point }) => point.compliance_pct !== null && point.compliance_pct !== undefined);
  const path = known
    .map(({ point, index }, order) => `${order ? "L" : "M"}${x(index)},${y(point.compliance_pct)}`)
    .join(" ");

  return (
    <svg
      className="posture-chart"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={`Compliance across assessments: ${points
        .map((point) => `${point.title} ${formatPct(point.compliance_pct)}`)
        .join("; ")}.`}
    >
      {[0, 50, 100].map((pct) => (
        <g key={pct}>
          <line className="posture-grid" x1={left} x2={width - right} y1={y(pct)} y2={y(pct)} />
          <text className="posture-axis" x={left - 6} y={y(pct) + 3} textAnchor="end">
            {`${pct}%`}
          </text>
        </g>
      ))}
      {known.length > 1 && <path className="posture-line" d={path} />}
      {known.map(({ point, index }) => (
        <circle
          key={point.assessment_id}
          className={`posture-point${point.is_current ? " posture-point--current" : ""}`}
          cx={x(index)}
          cy={y(point.compliance_pct)}
          r="4"
        />
      ))}
      {points.map((point, index) => (
        <text
          key={point.assessment_id}
          className="posture-axis"
          x={x(index)}
          y={height - 10}
          textAnchor="middle"
        >
          {point.is_current ? "This assessment" : formatDate(point.completed_at)}
        </text>
      ))}
    </svg>
  );
}

// AGRC-271: posture at a glance. The per-function numbers are the report's maturity summary and the
// trend reads each earlier assessment's own report, so the charts never disagree with the tables.
export default function PostureDashboard({
  summary,
  maturity,
  organizationId,
  assessmentId,
  accessToken,
}) {
  const [trend, setTrend] = useState(null);
  const [trendError, setTrendError] = useState("");
  const accessTokenRef = useRef(accessToken);

  useEffect(() => {
    accessTokenRef.current = accessToken;
  }, [accessToken]);

  useEffect(() => {
    let active = true;
    setTrend(null);
    setTrendError("");
    getPostureTrend(organizationId, assessmentId, accessTokenRef.current)
      .then((loaded) => {
        if (active) setTrend(loaded);
      })
      .catch((error) => {
        if (active) setTrendError(error?.message || "Unable to load the posture trend.");
      });
    return () => {
      active = false;
    };
  }, [organizationId, assessmentId]);

  const rows = maturity?.by_function || [];

  return (
    <div className="report-section posture-dashboard">
      <h3>Security posture (provisional)</h3>
      <p className="posture-note">
        Maturity uses Aligo&apos;s five-level scale, not a NIST rating. Levels derived by rule and
        the default target are provisional.
      </p>

      <h4>Average maturity by CSF function</h4>
      {rows.length === 0 ? (
        <p>No assessed subcategories yet, so there is no maturity by function.</p>
      ) : (
        <>
          <FunctionChart rows={rows} />
          <p className="posture-legend">
            <span className="posture-swatch posture-swatch--current" /> Average current{" "}
            <span className="posture-swatch posture-swatch--target" /> Average target
          </p>
          <div className="report-table-wrap">
            <table className="report-table" aria-label="Maturity by CSF function">
              <thead>
                <tr>
                  <th scope="col">Function</th>
                  <th scope="col">Assessed</th>
                  <th scope="col">Average current</th>
                  <th scope="col">Average target</th>
                  <th scope="col">Below target</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.function}>
                    <td>{FUNCTION_NAMES[row.function] || row.function}</td>
                    <td>{row.assessed}</td>
                    <td>{formatNumber(row.average_current)}</td>
                    <td>{formatNumber(row.average_target)}</td>
                    <td>{row.below_target}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <h4>Across assessments</h4>
      {trendError ? (
        <p role="alert">{trendError}</p>
      ) : trend === null ? (
        <p>Loading the posture trend…</p>
      ) : trend.points.length < 2 ? (
        <p>No earlier completed assessment of this organization to compare with yet.</p>
      ) : (
        <>
          {summary?.finalized < summary?.controls_in_scope && (
            <p className="posture-coverage">
              <strong>
                Partial review · {summary.finalized} of {summary.controls_in_scope} controls
                reviewed.
              </strong>{" "}
              Current compliance reflects reviewed controls only.
            </p>
          )}
          <TrendChart points={trend.points} />
          <div className="report-table-wrap">
            <table className="report-table" aria-label="Posture across assessments">
              <thead>
                <tr>
                  <th scope="col">Assessment</th>
                  <th scope="col">Completed</th>
                  <th scope="col">Compliance</th>
                  <th scope="col">Average current</th>
                  <th scope="col">Average target</th>
                </tr>
              </thead>
              <tbody>
                {trend.points.map((point) => (
                  <tr key={point.assessment_id}>
                    <td>
                      {point.title}
                      {point.is_current && " (this assessment)"}
                    </td>
                    <td>{formatDate(point.completed_at)}</td>
                    <td>
                      {formatPct(point.compliance_pct)}
                      {point.is_current && summary?.controls_in_scope > 0 && (
                        <small className="posture-count">
                          {summary.finalized} of {summary.controls_in_scope} reviewed
                        </small>
                      )}
                    </td>
                    <td>{formatNumber(point.average_current)}</td>
                    <td>{formatNumber(point.average_target)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
