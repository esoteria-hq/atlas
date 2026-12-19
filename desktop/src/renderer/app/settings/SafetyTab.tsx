// Settings › Safety & spend: global emergency stop and rolling hourly/daily USD spend caps.
import { useState } from "react";
import type { SafetyState } from "../../../contract/generated";
import { useSafety, useSafetyActions } from "../../api/safety";
import { ReadFailed, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { PrivateNetworkSection } from "./PrivateNetworkSection";
import { SettingsFrame } from "./SettingsFrame";
import { FIELD, Group, NOT_ANSWERED, notSaved, Row, ROWS, useOneChange } from "./settings-parts";

const MAX_HOURLY_CAP = 10_000;
const MAX_DAILY_CAP = 100_000;

function formatUsd(amount: number): string {
  return `$${amount.toFixed(2)}`;
}

function capInputText(cap: number | null): string {
  return cap === null ? "" : cap.toFixed(2);
}

function parseCap(
  raw: string,
  label: string,
  max: number,
): { ok: true; value: number | null } | { ok: false; error: string } {
  const trimmed = raw.trim();
  if (!trimmed) return { ok: true, value: null };
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    return { ok: false, error: `${label} must be greater than $0, or blank for no limit.` };
  }
  if (parsed > max) {
    return { ok: false, error: `${label} cannot exceed $${max.toLocaleString("en-US")}.` };
  }
  return { ok: true, value: Math.round(parsed * 10000) / 10000 };
}

function meterWidth(spent: number, cap: number | null): number {
  if (cap === null || cap <= 0) return spent > 0 ? 8 : 0;
  return Math.min(100, Math.round((spent / cap) * 100));
}

function meterColor(spent: number, cap: number | null): string {
  if (cap === null || cap <= 0) return "bg-ink";
  const pct = (spent / cap) * 100;
  if (pct >= 100) return "bg-warn";
  if (pct >= 75) return "bg-paused";
  return "bg-ink";
}

function remainingLine(state: SafetyState): string {
  const hourly =
    state.hourly_cap_usd === null
      ? "No hourly limit"
      : `${formatUsd(Math.max(0, state.hourly_cap_usd - state.hourly_spent_usd))} remaining this hour`;
  const daily =
    state.daily_cap_usd === null
      ? "No daily limit"
      : `${formatUsd(Math.max(0, state.daily_cap_usd - state.daily_spent_usd))} remaining today`;
  return `${hourly} · ${daily}`;
}

export function SafetyTab() {
  const read = useSafety();
  const data = read.data;
  const offline = useOffline();
  return (
    <SettingsFrame tab="safety">
      {read.isError && !data ? (
        <ReadFailed what="safety and spend settings" onRetry={() => void read.refetch()} />
      ) : !data ? (
        <Skeleton rows={3} />
      ) : (
        <>
          <EmergencyStopSection state={data} offline={offline} />
          <SpendCapsSection
            key={`${data.hourly_cap_usd ?? "none"}:${data.daily_cap_usd ?? "none"}`}
            state={data}
            offline={offline}
          />
          <PrivateNetworkSection offline={offline} />
        </>
      )}
    </SettingsFrame>
  );
}

function EmergencyStopSection({ state, offline }: { state: SafetyState; offline: boolean }) {
  const actions = useSafetyActions();
  const { one, locked } = useOneChange();
  const [reason, setReason] = useState(() => (state.active ? state.reason : ""));

  const toggle = async () => {
    const done = await one(state.active ? actions.resume() : actions.stop(reason));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    if (state.active) {
      setReason("");
      toast("Atlas resumed.");
    } else {
      toast("Emergency stop engaged.");
    }
  };

  return (
    <Group title="Emergency stop">
      <ul className={cn(ROWS, state.active && "ring-1 ring-warn/30")}>
        <li className="flex flex-wrap items-start justify-between gap-4 px-sheet py-4">
          <div className="flex min-w-[220px] flex-1 flex-col gap-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-row font-medium text-ink">Global kill switch</span>
              <span
                className={cn(
                  "inline-flex items-center rounded-full px-2 py-0.5 text-faint font-medium",
                  state.active ? "bg-warn-soft text-warn" : "bg-settled-soft text-settled",
                )}
              >
                {state.active ? "Stopped" : "Running"}
              </span>
            </div>
            <p className="m-0 text-meta text-ink-3">
              {offline
                ? `${NOT_ANSWERED} Emergency stop changes wait until Atlas is back.`
                : state.active
                  ? state.reason
                    ? `Halted across chat and background routines: "${state.reason}".`
                    : "All model calls, tool calls, and scheduled routines are halted until you resume."
                  : "Immediately halts all model requests, tool calls, and scheduled routines until you resume. Persists across restarts."}
            </p>
            {!state.active && (
              <input
                type="text"
                aria-label="Emergency stop reason"
                value={reason}
                maxLength={240}
                disabled={locked}
                placeholder="Optional reason (e.g. Investigating runaway routine)"
                onChange={(event) => setReason(event.target.value)}
                className={cn(FIELD, "mt-1 w-full")}
              />
            )}
          </div>
          <Button
            size="sm"
            variant={state.active ? "primary" : "sever"}
            disabled={locked}
            keepWidth
            onClick={() => void toggle()}
          >
            {state.active ? "Resume Atlas" : "Emergency stop"}
          </Button>
        </li>
      </ul>
    </Group>
  );
}

function SpendCapsSection({ state, offline }: { state: SafetyState; offline: boolean }) {
  const actions = useSafetyActions();
  const { one, locked } = useOneChange();
  const [hourlyText, setHourlyText] = useState(() => capInputText(state.hourly_cap_usd));
  const [dailyText, setDailyText] = useState(() => capInputText(state.daily_cap_usd));
  const [validationError, setValidationError] = useState<string | null>(null);

  const save = async () => {
    const hourly = parseCap(hourlyText, "Hourly cap", MAX_HOURLY_CAP);
    if (!hourly.ok) {
      setValidationError(hourly.error);
      return;
    }
    const daily = parseCap(dailyText, "Daily cap", MAX_DAILY_CAP);
    if (!daily.ok) {
      setValidationError(daily.error);
      return;
    }
    setValidationError(null);
    const done = await one(actions.saveSpendCaps(hourly.value, daily.value));
    if (!done.ok) {
      toast(notSaved(done.error, { refusals: true }));
      return;
    }
    toast("Spend caps saved.");
  };

  return (
    <Group title="Rolling spend caps">
      <ul className={ROWS}>
        <Row
          title="Automatic USD guardrails"
          sub={
            offline
              ? `${NOT_ANSWERED} Spend cap changes wait until Atlas is back.`
              : "Pause new model calls automatically if rolling spend reaches either cap. Leave blank for no limit."
          }
        >
          {null}
        </Row>
        <li className="px-sheet py-4">
          <div className="grid grid-cols-2 gap-3.5 max-[560px]:grid-cols-1">
            <SpendCapBox
              label="Last 60 minutes"
              inputLabel="Hourly cap USD"
              caption="Hourly cap $"
              spent={state.hourly_spent_usd}
              cap={state.hourly_cap_usd}
              value={hourlyText}
              disabled={locked}
              onChange={(next) => {
                setHourlyText(next);
                setValidationError(null);
              }}
            />
            <SpendCapBox
              label="Last 24 hours"
              inputLabel="Daily cap USD"
              caption="Daily cap $"
              spent={state.daily_spent_usd}
              cap={state.daily_cap_usd}
              value={dailyText}
              disabled={locked}
              onChange={(next) => {
                setDailyText(next);
                setValidationError(null);
              }}
            />
          </div>
          {validationError && (
            <p role="alert" className="m-0 mt-3 text-meta text-warn">
              {validationError}
            </p>
          )}
        </li>
        <li className="flex flex-wrap items-center justify-between gap-3 px-sheet py-3.5">
          <span className="text-faint text-ink-3">{remainingLine(state)}</span>
          <Button size="sm" variant="primary" disabled={locked} onClick={() => void save()}>
            Save caps
          </Button>
        </li>
      </ul>
    </Group>
  );
}

function SpendCapBox({
  label,
  inputLabel,
  caption,
  spent,
  cap,
  value,
  disabled,
  onChange,
}: {
  label: string;
  inputLabel: string;
  caption: string;
  spent: number;
  cap: number | null;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const figure =
    cap === null ? `${formatUsd(spent)} (no cap)` : `${formatUsd(spent)} / ${formatUsd(cap)}`;
  return (
    <div className="flex flex-col gap-2 rounded-paper border border-hair-2 bg-paper p-3.5">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-meta font-medium text-ink-2">{label}</span>
        <span className="text-meta font-bold text-ink tabular-nums">{figure}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-well">
        <div
          className={cn("h-full rounded-full transition-[width]", meterColor(spent, cap))}
          style={{ width: `${meterWidth(spent, cap)}%` }}
        />
      </div>
      <label className="mt-1 flex items-center gap-2 text-faint text-ink-3">
        <span>{caption}</span>
        <input
          type="text"
          inputMode="decimal"
          aria-label={inputLabel}
          value={value}
          disabled={disabled}
          placeholder="No limit"
          onChange={(event) => onChange(event.target.value)}
          className="w-24 rounded-paper border border-hair bg-paper-2 px-2.5 py-1.5 text-meta font-medium text-ink tabular-nums outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink disabled:opacity-60"
        />
      </label>
    </div>
  );
}
