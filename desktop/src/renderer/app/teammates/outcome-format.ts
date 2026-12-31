// Formatting, progress, and chart helpers shared across Teammate Outcome cards and details.
import type {
  OutcomeBudgetPeriod,
  OutcomeCadence,
  OutcomeDirection,
  OutcomeStatus,
  OutcomeTaskStatus,
  TeammateOutcomeReadingView,
  TeammateOutcomeSummary,
} from "../../../contract/generated";
import type { CardState } from "../../components/card-frame";

const NUMBER_FORMAT = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const USD_FORMAT = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export const CADENCE_LABEL: Record<OutcomeCadence, string> = {
  hourly: "Hourly",
  daily: "Daily",
  weekly: "Weekly",
};

export const BUDGET_PERIOD_LABEL: Record<OutcomeBudgetPeriod, string> = {
  none: "No cap",
  lifetime: "Lifetime",
  monthly: "Monthly",
};

export const BUDGET_PERIOD_OPTIONS: readonly { value: OutcomeBudgetPeriod; label: string }[] = [
  { value: "none", label: "No cap" },
  { value: "lifetime", label: "Lifetime" },
  { value: "monthly", label: "Monthly" },
];

export const BUDGET_PRESETS: readonly number[] = [5, 15, 50];

export const INVALID_BUDGET_ERROR = "Enter an amount above $0, or choose No cap.";

export function parsePositiveBudgetUsd(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

export const TASK_STATUS_LABEL: Record<OutcomeTaskStatus, string> = {
  todo: "Todo",
  working: "Working",
  done: "Done",
};

export const OUTCOME_STATUS_PILL: Record<OutcomeStatus, CardState> = {
  proposed: { word: "Proposed", tone: "handed" },
  scoping: { word: "Scoping", tone: "working" },
  awaiting_approval: { word: "Awaiting approval", tone: "handed" },
  running: { word: "Running", tone: "working" },
  paused_budget: { word: "Paused · budget", tone: "stopped" },
  completed: { word: "Completed", tone: "success" },
  stopped: { word: "Stopped", tone: "quiet" },
};

function formatNumber(value: number): string {
  return NUMBER_FORMAT.format(value);
}

export function formatMetricValue(value: number | null | undefined, unit: string): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "Pending";
  const num = formatNumber(value);
  const trimmed = unit.trim();
  if (!trimmed) return num;
  if (trimmed === "%") return `${num}%`;
  if (trimmed === "$") return `$${num}`;
  return `${num} ${trimmed}`;
}

export function formatUsd(amount: number): string {
  return USD_FORMAT.format(Number.isFinite(amount) ? amount : 0);
}

export function formatBudgetSummary(
  period: OutcomeBudgetPeriod,
  usd: number | null | undefined,
): string {
  if (period === "none" || usd === null || usd === undefined) return "No cap";
  return period === "monthly" ? `${formatUsd(usd)} / month` : `${formatUsd(usd)} lifetime`;
}

export function computeOutcomeProgress(
  baseline: number | null | undefined,
  latest: number | null | undefined,
  target: number | null | undefined,
  direction: OutcomeDirection,
): number | null {
  if (baseline === null || baseline === undefined || target === null || target === undefined) {
    return null;
  }
  const current = latest ?? baseline;
  const span = target - baseline;
  if (span === 0) return current === target ? 100 : 0;
  const aligned =
    (direction === "up" && target > baseline) || (direction === "down" && target < baseline);
  if (!aligned) {
    const met = direction === "up" ? current >= target : current <= target;
    return met ? 100 : 0;
  }
  const raw = ((current - baseline) / span) * 100;
  return Math.max(0, Math.min(100, Math.round(raw)));
}

export function computeRecentDelta(
  readings: readonly TeammateOutcomeReadingView[],
  unit: string,
): string | null {
  if (readings.length < 2) return null;
  const first = readings[0];
  const last = readings[readings.length - 1];
  if (!first || !last) return null;
  const diff = last.value - first.value;
  if (Math.abs(diff) < 1e-9) return "No change";
  const amount = formatMetricValue(Math.abs(diff), unit);
  return diff > 0 ? `Up ${amount}` : `Down ${amount}`;
}

type OutcomeChartMode = "percent" | "bar" | "line";

const DISCRETE_UNITS = new Set([
  "meetings",
  "meeting",
  "bugs",
  "bug",
  "prs",
  "pr",
  "minutes",
  "minute",
  "min",
  "mins",
  "hours",
  "hour",
  "hr",
  "hrs",
  "days",
  "day",
  "tickets",
  "ticket",
  "issues",
  "issue",
  "items",
  "item",
  "calls",
  "call",
  "leads",
  "lead",
  "deals",
  "deal",
  "count",
]);

export function chooseChartMode(
  unit: string,
  readings: readonly TeammateOutcomeReadingView[],
): OutcomeChartMode {
  const normalized = unit.trim().toLowerCase();
  if (normalized === "%") return "percent";
  if (readings.length > 0 && readings.length <= 14) {
    const allWhole = readings.every((r) => Number.isInteger(r.value));
    if (DISCRETE_UNITS.has(normalized) || allWhole) return "bar";
  }
  return "line";
}

export function headerOutcomePillLabel(summary: TeammateOutcomeSummary): string {
  if (summary.status === "paused_budget") return "Paused · budget";
  if (summary.has_pending_approval) return "Outcome waiting";
  if (summary.target !== null && summary.target !== undefined) {
    const current = summary.latest_value ?? summary.baseline;
    if (current !== null && current !== undefined) {
      return `${formatNumber(current)} / ${formatMetricValue(summary.target, summary.unit)}`;
    }
    return `Target ${formatMetricValue(summary.target, summary.unit)}`;
  }
  if (summary.status === "scoping") return "Scoping Outcome";
  return summary.title || summary.metric_name || "Outcome";
}
