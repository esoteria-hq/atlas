// The kit's one stylesheet: the theme as CSS variables and every block's class (`ac-…`).
import type { CanvasTheme } from "./theme";

export function stylesheet(theme: CanvasTheme): string {
  const vars = {
    "--ac-bg": theme.bg.base,
    "--ac-bg-subtle": theme.bg.subtle,
    "--ac-bg-elevated": theme.bg.elevated,
    "--ac-text": theme.text.primary,
    "--ac-text-2": theme.text.secondary,
    "--ac-text-3": theme.text.tertiary,
    "--ac-on-colour": theme.text.onColor,
    "--ac-accent": theme.text.accent,
    "--ac-success": theme.text.success,
    "--ac-warning": theme.text.warning,
    "--ac-danger": theme.text.danger,
    "--ac-hover": theme.fill.hover,
    "--ac-fill-accent": theme.fill.accent,
    "--ac-accent-soft": theme.fill.accentSubtle,
    "--ac-success-soft": theme.fill.successSubtle,
    "--ac-warning-soft": theme.fill.warningSubtle,
    "--ac-danger-soft": theme.fill.dangerSubtle,
    "--ac-line": theme.border.default,
    "--ac-line-soft": theme.border.subtle,
    "--ac-line-strong": theme.border.strong,
    "--ac-focus": theme.border.focus,
    "--ac-font": theme.font.family,
    "--ac-mono": theme.font.mono,
  };
  const root = Object.entries(vars)
    .map(([name, value]) => `${name}: ${value};`)
    .join(" ");
  return `:root { ${root} color-scheme: ${theme.kind}; }
${RULES}`;
}

const RULES = `
* { box-sizing: border-box; }
html, body { margin: 0; background: var(--ac-bg); color: var(--ac-text); font-family: var(--ac-font);
  font-size: 14px; line-height: 1.55; -webkit-font-smoothing: antialiased; }
.ac-page { margin: 0 auto; padding: 32px 24px 48px; }
.ac-page[data-width="column"] { max-width: 700px; }
.ac-page[data-width="wide"] { max-width: 1280px; }
.ac-page[data-width="full"] { max-width: none; }
.ac-page > * + * { margin-top: 24px; }
.ac-title { font-size: 26px; line-height: 1.15; font-weight: 600; margin: 0; letter-spacing: -0.01em; }
.ac-summary { color: var(--ac-text-2); margin: 8px 0 0; font-size: 15px; }
.ac-sources { color: var(--ac-text-3); font-size: 12px; margin: 8px 0 0; }
.ac-section > * + * { margin-top: 12px; }
.ac-section-head { display: flex; align-items: baseline; gap: 12px; }
.ac-heading { font-size: 17px; line-height: 1.3; font-weight: 600; margin: 0; flex: 1; }
.ac-caption { color: var(--ac-text-3); font-size: 12px; }
.ac-collapse { background: none; border: 0; color: var(--ac-text-3); cursor: pointer; font: inherit; padding: 0; }
.ac-text { margin: 0; }
.ac-text + .ac-text { margin-top: 8px; }
.ac-callout { border-left: 2px solid var(--ac-line-strong); padding: 4px 0 4px 14px; }
.ac-callout[data-tone="info"] { border-color: var(--ac-accent); }
.ac-callout[data-tone="success"] { border-color: var(--ac-success); }
.ac-callout[data-tone="warning"] { border-color: var(--ac-warning); }
.ac-callout[data-tone="danger"] { border-color: var(--ac-danger); }
.ac-lead { font-weight: 600; margin-right: 6px; }
.ac-quote { margin: 0; padding-left: 14px; border-left: 2px solid var(--ac-line); color: var(--ac-text-2); font-size: 15px; }
.ac-cite { display: block; margin-top: 6px; font-size: 12px; color: var(--ac-text-3); font-style: normal; }
.ac-divider { border: 0; border-top: 1px solid var(--ac-line); margin: 0; }
.ac-toc { margin: 0; padding: 0; list-style: none; }
.ac-toc a { color: var(--ac-text-2); text-decoration: none; }
.ac-toc a:hover { color: var(--ac-text); }
.ac-status { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 500; color: var(--ac-text-2); }
.ac-status::before { content: ""; width: 6px; height: 6px; border-radius: 99px; background: var(--ac-text-3); }
.ac-status[data-tone="success"]::before { background: var(--ac-success); }
.ac-status[data-tone="warning"]::before { background: var(--ac-warning); }
.ac-status[data-tone="danger"]::before { background: var(--ac-danger); }
.ac-status[data-tone="accent"]::before { background: var(--ac-accent); }
.ac-list { margin: 0; padding-left: 20px; }
.ac-list li + li { margin-top: 4px; }
.ac-list[data-marker] { list-style: none; padding-left: 0; }
.ac-list[data-marker] > li { padding-left: 20px; position: relative; }
.ac-list[data-marker="pro"] > li::before { content: "+"; position: absolute; left: 2px; color: var(--ac-success); font-weight: 600; }
.ac-list[data-marker="con"] > li::before { content: "\\2212"; position: absolute; left: 2px; color: var(--ac-danger); font-weight: 600; }
.ac-steps { list-style: none; margin: 0; padding: 0; counter-reset: step; }
.ac-steps > li { counter-increment: step; position: relative; padding-left: 32px; }
.ac-steps > li + li { margin-top: 12px; }
.ac-steps > li::before { content: counter(step); position: absolute; left: 0; top: 0; width: 22px; height: 22px;
  border-radius: 99px; border: 1px solid var(--ac-line-strong); font-size: 12px; display: grid; place-items: center; color: var(--ac-text-2); }
.ac-step-title { font-weight: 500; }
.ac-detail { color: var(--ac-text-2); }
.ac-meta { color: var(--ac-text-3); font-size: 12px; }
.ac-rows { margin: 0; padding: 0; list-style: none; }
.ac-row { display: flex; gap: 12px; align-items: baseline; padding: 10px 0; border-top: 1px solid var(--ac-line-soft); }
.ac-row:first-child { border-top: 0; }
.ac-row-main { flex: 1; min-width: 0; }
.ac-row-lead { color: var(--ac-text-3); font-variant-numeric: tabular-nums; min-width: 24px; }
.ac-check { display: flex; gap: 10px; align-items: baseline; }
.ac-box { width: 14px; height: 14px; border: 1px solid var(--ac-line-strong); border-radius: 4px; flex: none;
  display: inline-grid; place-items: center; font-size: 10px; line-height: 1; transform: translateY(2px); }
.ac-box[data-done="true"] { background: var(--ac-text); border-color: var(--ac-text); color: var(--ac-bg); }
.ac-props { display: grid; grid-template-columns: minmax(120px, max-content) 1fr; gap: 6px 24px; margin: 0; }
.ac-props dt { color: var(--ac-text-3); }
.ac-props dd { margin: 0; }
.ac-proscons { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.ac-table-wrap { overflow-x: auto; }
.ac-table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
.ac-table th { text-align: left; font-weight: 500; color: var(--ac-text-3); padding: 6px 12px 6px 0; border-bottom: 1px solid var(--ac-line); white-space: nowrap; }
.ac-table td { padding: 8px 12px 8px 0; border-bottom: 1px solid var(--ac-line-soft); vertical-align: top; }
.ac-table [data-align="end"] { text-align: right; }
.ac-table td[data-emphasis="true"] { font-weight: 600; }
.ac-tone-success { color: var(--ac-success); }
.ac-tone-warning { color: var(--ac-warning); }
.ac-tone-danger { color: var(--ac-danger); }
.ac-card { border: 1px solid var(--ac-line); border-radius: 16px; padding: 20px; }
.ac-grid { display: grid; gap: 16px; align-items: start; }
.ac-grid:not([data-joined="true"]):not([data-plain="true"]) > * { border: 1px solid var(--ac-line); border-radius: 16px; padding: 20px; }
.ac-grid .ac-card { border: 0; border-radius: 0; padding: 0; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.ac-grid[data-joined="true"] { gap: 0; border: 1px solid var(--ac-line); border-radius: 8px; }
.ac-grid[data-joined="true"] > * { padding: 16px; border-left: 1px solid var(--ac-line); }
.ac-grid[data-joined="true"] > *:first-child { border-left: 0; }
.ac-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 24px; }
.ac-metric-value { font-size: 28px; line-height: 1.1; font-weight: 600; font-variant-numeric: tabular-nums; letter-spacing: -0.01em; }
.ac-metric-label { color: var(--ac-text-2); font-size: 13px; margin-top: 4px; }
.ac-segmented { display: inline-flex; border: 1px solid var(--ac-line); border-radius: 8px; padding: 2px; gap: 2px; }
.ac-segmented button { border: 0; background: none; font: inherit; font-size: 13px; color: var(--ac-text-2); padding: 4px 10px; border-radius: 6px; cursor: pointer; }
.ac-segmented button[aria-pressed="true"] { background: var(--ac-hover); color: var(--ac-text); font-weight: 500; }
.ac-count { color: var(--ac-text-3); margin-left: 4px; }
.ac-button { font: inherit; font-size: 13px; padding: 6px 12px; border-radius: 8px; border: 1px solid var(--ac-line); background: none; color: var(--ac-text); cursor: pointer; }
.ac-button:hover { background: var(--ac-hover); }
.ac-button[data-variant="primary"] { background: var(--ac-fill-accent); border-color: var(--ac-fill-accent); color: var(--ac-on-colour); }
.ac-button:disabled { opacity: 0.5; cursor: default; }
.ac-field { display: inline-flex; flex-direction: column; gap: 4px; font-size: 13px; }
.ac-field > span { color: var(--ac-text-3); font-size: 12px; }
.ac-field input, .ac-field select { font: inherit; padding: 6px 10px; border-radius: 8px; border: 1px solid var(--ac-line); background: var(--ac-bg); color: var(--ac-text); }
.ac-toggle { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; cursor: pointer; }
.ac-switch { width: 30px; height: 18px; flex: none; border-radius: 6px; background: var(--ac-line-strong); position: relative; }
.ac-switch::after { content: ""; position: absolute; top: 4px; left: 5px; width: 4px; height: 10px; border-radius: 2px; background: var(--ac-text-3); transition: transform 0.26s cubic-bezier(0.32, 0.72, 0, 1); }
.ac-switch[data-on="true"] { background: var(--ac-fill-accent); }
.ac-switch[data-on="true"]::after { transform: translateX(16px); background: var(--ac-bg); }
.ac-chart { width: 100%; display: block; overflow: visible; }
.ac-chart text { fill: var(--ac-text-3); font-size: 11px; font-family: var(--ac-font); }
.ac-chart .ac-value { fill: var(--ac-text); font-variant-numeric: tabular-nums; }
.ac-chart .ac-axis { stroke: var(--ac-line); }
.ac-chart .ac-grid-line { stroke: var(--ac-line-soft); }
.ac-bars { display: grid; grid-template-columns: minmax(80px, max-content) 1fr max-content; gap: 8px 12px; align-items: center; font-size: 13px; }
.ac-bar-track { height: 10px; }
.ac-bar { height: 10px; border-radius: 2px; }
.ac-bar-value { font-variant-numeric: tabular-nums; text-align: right; }
.ac-legend { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 12px; color: var(--ac-text-2); }
.ac-legend span { display: inline-flex; align-items: center; gap: 6px; }
.ac-swatch { width: 10px; height: 10px; border-radius: 2px; display: inline-block; }
.ac-swatch[data-dot="true"] { border-radius: 99px; }
.ac-cal { display: grid; font-size: 12px; border-top: 1px solid var(--ac-line); }
.ac-cal-day { border-bottom: 1px solid var(--ac-line-soft); border-right: 1px solid var(--ac-line-soft); padding: 6px; min-height: 72px; }
.ac-cal-head { color: var(--ac-text-3); padding: 6px; border-bottom: 1px solid var(--ac-line); }
.ac-cal-out { color: var(--ac-text-3); }
.ac-cal-today .ac-cal-num { color: var(--ac-accent); font-weight: 600; }
.ac-event { margin-top: 4px; padding: 2px 6px; border-radius: 4px; background: var(--ac-accent-soft); color: var(--ac-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ac-event[data-free="true"] { background: none; border: 1px dashed var(--ac-line-strong); color: var(--ac-text-2); }
.ac-event[data-flag="true"] { background: var(--ac-warning-soft); }
.ac-event[data-selected="true"] { outline: 2px solid var(--ac-focus); }
.ac-timeline { position: relative; border-left: 1px solid var(--ac-line); }
.ac-timeline .ac-event { position: absolute; left: 8px; right: 8px; margin: 0; white-space: normal; }
.ac-hour { position: absolute; left: -48px; width: 40px; text-align: right; color: var(--ac-text-3); font-size: 11px; transform: translateY(-50%); }
.ac-hour-line { position: absolute; left: 0; right: 0; border-top: 1px solid var(--ac-line-soft); }
.ac-mark { position: absolute; left: 0; right: 0; border-top: 1px solid var(--ac-danger); }
.ac-mark span { position: absolute; right: 0; top: -16px; font-size: 11px; color: var(--ac-danger); }
.ac-node rect, .ac-node polygon, .ac-node circle { fill: var(--ac-bg); stroke: var(--ac-line-strong); }
.ac-node text { fill: var(--ac-text); font-size: 12px; }
.ac-node .ac-node-detail { fill: var(--ac-text-3); font-size: 11px; }
.ac-edge { stroke: var(--ac-line-strong); fill: none; }
.ac-avatar { display: inline-grid; place-items: center; border-radius: 99px; font-weight: 600; color: var(--ac-on-colour); flex: none; }
.ac-avatar[data-neutral="true"] { background: var(--ac-bg-subtle) !important; color: var(--ac-text-2); border: 1px solid var(--ac-line); }
.ac-stack { display: inline-flex; align-items: center; }
.ac-stack > * + * { margin-left: -6px; box-shadow: 0 0 0 2px var(--ac-bg); }
.ac-stack-label { margin-left: 8px; color: var(--ac-text-2); font-size: 13px; }
.ac-image { margin: 0; }
.ac-image img { display: block; max-width: 100%; border-radius: 8px; }
.ac-image figcaption { color: var(--ac-text-3); font-size: 12px; margin-top: 6px; }
.ac-links { list-style: none; margin: 0; padding: 0; }
.ac-links li { padding: 10px 0; border-top: 1px solid var(--ac-line-soft); }
.ac-links li:first-child { border-top: 0; }
.ac-links a { color: var(--ac-text); text-decoration: none; font-weight: 500; }
.ac-links a:hover { text-decoration: underline; }
.ac-equation { display: flex; align-items: center; justify-content: center; gap: 16px; font-family: "Times New Roman", serif; font-size: 18px; padding: 8px 0; }
.ac-equation-label { position: absolute; right: 0; font-family: var(--ac-font); font-size: 13px; color: var(--ac-text-3); }
.ac-frac { display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; margin: 0 2px; }
.ac-frac > span:first-child { border-bottom: 1px solid currentColor; padding: 0 3px; }
.ac-frac > span { padding: 0 3px; line-height: 1.2; }
.ac-sqrt { border-top: 1px solid currentColor; padding: 0 2px; margin-left: 1px; }
.ac-sum { display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; line-height: 1; }
.ac-sum-sign { font-size: 1.6em; }
.ac-sum small { font-size: 0.6em; }
.ac-stamp { color: var(--ac-text-3); font-size: 12px; }
.ac-venn text { fill: var(--ac-text); font-size: 12px; }
.ac-map { display: flex; flex-direction: column; gap: 10px; }
.ac-map-toolbar, .ac-scene3d-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.ac-map-controls, .ac-scene3d-controls { display: inline-flex; align-items: center; gap: 6px; }
.ac-map-svg { width: 100%; display: block; border-radius: 10px; border: 1px solid var(--ac-line); touch-action: none; user-select: none; }
.ac-map-detail { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: baseline; padding: 8px 12px; border-radius: 8px; background: var(--ac-bg-subtle); font-size: 13px; }
.ac-viz { display: flex; flex-direction: column; gap: 10px; }
.ac-viz-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; flex-wrap: wrap; min-height: 18px; }
.ac-viz-readout { min-height: 18px; font-variant-numeric: tabular-nums; }
.ac-gauge { align-items: center; }
.ac-sparkline { display: inline-flex; align-items: center; gap: 6px; vertical-align: middle; }
.ac-sparkline svg { display: block; overflow: visible; }
.ac-scene3d { display: flex; flex-direction: column; gap: 10px; }
.ac-scene3d-canvas { width: 100%; display: block; border-radius: 10px; border: 1px solid var(--ac-line-soft); cursor: grab; touch-action: none; }
.ac-scene3d-canvas:active { cursor: grabbing; }
.ac-routine-btn, .ac-action-btn { font-weight: 500; }
[data-canvas-picking="true"] [data-canvas-at]:hover { outline: 2px solid var(--ac-focus); outline-offset: 2px; cursor: crosshair; }
@media (max-width: 560px) {
  .ac-page { padding: 20px 16px 32px; }
  .ac-proscons { grid-template-columns: 1fr; }
  .ac-grid { grid-template-columns: 1fr !important; }
  .ac-grid[data-joined="true"] > * { border-left: 0; border-top: 1px solid var(--ac-line); }
}
@media print {
  :root {
    --ac-bg: #ffffff !important;
    --ac-bg-subtle: #f3f2f4 !important;
    --ac-bg-elevated: #ffffff !important;
    --ac-text: #121117 !important;
    --ac-text-2: #3f3d46 !important;
    --ac-text-3: #65626d !important;
    --ac-line: rgba(18, 17, 23, 0.12) !important;
    --ac-line-soft: rgba(18, 17, 23, 0.08) !important;
    --ac-line-strong: rgba(18, 17, 23, 0.24) !important;
    color-scheme: light;
  }
  html, body { background: #ffffff !important; color: #121117 !important; }
  .ac-collapse, .ac-segmented, .ac-button, .ac-routine-btn, .ac-action-btn,
  .ac-map-controls, .ac-scene3d-controls { display: none !important; }
  .ac-card, .ac-chart, .ac-map, .ac-scene3d, .ac-table tr { break-inside: avoid; }
}
`;
