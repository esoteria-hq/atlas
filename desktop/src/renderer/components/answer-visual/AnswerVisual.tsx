// Atlas's own small visual on an answer (FIX-SPEC-PILL P23): the catalog's showing lane, one
// component the capsule draws now and the chat can draw later from the same field. Its CSS is in
// literal values (no Tailwind, no theme) so both pages may load it. One size today, compact. Ink
// and muted only: a number read off a dashboard is an Answer. Looked at, not worked: no hover, no
// tooltip, nothing in motion, nothing fetched.
import type { AnswerVisual as Visual } from "../../../shared/answer-visual";
import { chartScale } from "../../../shared/answer-visual";
import "./answer-visual.css";

/** A cell that holds only a figure: digits, a currency sign, %, separators or a sign. */
const NUMBER = /^[\s$€£¥+\-−.,%\d]+$/u;

export function AnswerVisual({ visual }: { visual: Visual }) {
  if (visual.kind === "figure")
    return (
      <div className="answer-visual" data-kind="figure">
        <p className="answer-visual-label">{visual.label}</p>
        <p className="answer-visual-value">{visual.value}</p>
        {visual.change && (
          <p className="answer-visual-change">
            <svg viewBox="0 0 10 10" aria-hidden="true">
              {visual.change.direction === "up" && <path d="M5 8.5V1.5M2 4.5l3-3 3 3" />}
              {visual.change.direction === "down" && <path d="M5 1.5v7M2 5.5l3 3 3-3" />}
              {visual.change.direction === "flat" && <path d="M1.5 5h7" />}
            </svg>
            <span>{visual.change.text}</span>
          </p>
        )}
      </div>
    );
  if (visual.kind === "table")
    return (
      <div className="answer-visual" data-kind="table">
        <table>
          <thead>
            <tr>
              {visual.columns.map((column) => (
                <th key={column}>{column}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visual.rows.map((row, r) => (
              <tr key={r}>
                {row.map((cell, c) => (
                  <td key={c} data-number={NUMBER.test(cell) && cell.trim() ? "" : undefined}>
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  return <Chart visual={visual} />;
}

const HEIGHT = 96;
const WIDTH = 300;

function Chart({ visual }: { visual: Extract<Visual, { kind: "chart" }> }) {
  const { points } = visual;
  const y = chartScale(
    points.map((point) => point.value),
    HEIGHT,
  );
  const first = points[0];
  const last = points.at(-1);
  const said = first && last ? `${first.label} ${first.value} to ${last.label} ${last.value}` : "";
  const step = WIDTH / points.length;
  const bar = Math.min(24, step - 2);
  return (
    <div className="answer-visual" data-kind="chart">
      <p className="answer-visual-label">{visual.label}</p>
      <svg
        className="answer-visual-chart"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`${visual.label}: ${said}`}
      >
        <line className="answer-visual-base" x1="0" x2={WIDTH} y1={y(0)} y2={y(0)} />
        {visual.form === "line" ? (
          <>
            <polyline
              className="answer-visual-line"
              points={points
                .map((point, i) => `${(i / (points.length - 1)) * WIDTH},${y(point.value)}`)
                .join(" ")}
            />
            {last && <circle className="answer-visual-dot" cx={WIDTH} cy={y(last.value)} r="3" />}
          </>
        ) : (
          points.map((point, i) => (
            <rect
              key={i}
              className="answer-visual-bar"
              x={i * step + (step - bar) / 2}
              y={Math.min(y(point.value), y(0))}
              width={bar}
              height={Math.abs(y(0) - y(point.value))}
              rx="2"
            />
          ))
        )}
      </svg>
      <p className="answer-visual-ends" aria-hidden="true">
        <span>{first?.label}</span>
        <span>{last?.label}</span>
        <span className="answer-visual-last">
          {last ? `${last.value}${visual.unit ?? ""}` : ""}
        </span>
      </p>
    </div>
  );
}
