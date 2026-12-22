// A plan's limits: how much of each is used and when it starts again. Drawn the same in Settings,
// under the composer's ring and wherever a plan is picked.
import type { PlanUsageView, PlanWindowView } from "../../contract/generated";
import { PLAN_NAME, usedWords } from "../api/plan-usage";
import { nextWhenOf, pastWhenOf } from "../lib/time";
import { useNow } from "../lib/use-now";

const OLD_MS = 5 * 60_000;

export function Meter({ label, percent }: { label: string; percent: number }) {
  const shown = Math.min(100, Math.max(0, percent));
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(shown)}
      className="h-1.5 w-full overflow-hidden rounded-full bg-paper-3"
    >
      <div
        className="h-full rounded-full bg-ink"
        style={{ width: shown === 0 ? 0 : `${Math.max(2, shown)}%` }}
      />
    </div>
  );
}

export function PlanLimits({ plan }: { plan: PlanUsageView }) {
  const now = useNow(60_000);
  if (plan.windows.length === 0) {
    return (
      <p className="m-0 text-faint text-ink-3">
        {PLAN_NAME[plan.name]} can't say how much is used right now.
      </p>
    );
  }
  const old = plan.read_at !== null && now - plan.read_at * 1000 > OLD_MS;
  return (
    <div className="flex flex-col gap-2.5">
      {plan.windows.map((window) => (
        <Limit key={`${window.label}:${window.model ?? ""}`} window={window} now={now} />
      ))}
      {old && plan.read_at !== null && (
        <p className="m-0 text-faint text-ink-3">
          As of {pastWhenOf(plan.read_at * 1000, new Date(now))}
        </p>
      )}
    </div>
  );
}

function Limit({ window, now }: { window: PlanWindowView; now: number }) {
  const label = window.model ? `${window.label}, ${window.model}` : window.label;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-baseline justify-between gap-3 text-faint">
        <span className="min-w-0 truncate text-ink-2">{label}</span>
        <span className="flex-none text-ink">{usedWords(window)}</span>
      </div>
      <Meter label={label} percent={window.used_percent} />
      {window.resets_at !== null && (
        <span className="text-faint text-ink-3">
          Resets {nextWhenOf(window.resets_at * 1000, new Date(now))}
        </span>
      )}
    </div>
  );
}
