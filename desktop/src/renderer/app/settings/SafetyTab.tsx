// Settings › Spending: what Atlas may spend in an hour and in a day, each a bar to pull, kept as
// it is let go. An exact amount can be typed at its end.
import { type KeyboardEvent, useRef, useState } from "react";
import type { SafetyState } from "../../../contract/generated";
import { useSafety, useSafetyActions } from "../../api/safety";
import { ReadFailed, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { FIELD_LOOK } from "../../components/ui/field";
import { attempt } from "../../lib/attempt";
import { after } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { DotBar } from "../../components/dot-bar";
import { SettingsFrame } from "./SettingsFrame";
import { NOT_ANSWERED, NOTE, notSaved, ROWS } from "./settings-parts";

const HOURLY = {
  name: "Hourly limit",
  most: 10_000,
  stops: [1, 2, 3, 5, 8, 10, 15, 20, 30, 50, 75, 100, 200, 500],
} as const;
const DAILY = {
  name: "Daily limit",
  most: 100_000,
  stops: [5, 10, 15, 20, 30, 50, 75, 100, 150, 200, 300, 500, 1000, 2000],
} as const;
type Kind = typeof HOURLY | typeof DAILY;

/** How long after the last arrow key a limit is kept, so a walk along the bar is one change. */
const WALK_MS = 600;

const usd = (amount: number): string => `$${amount.toFixed(2)}`;

function parseCap(
  raw: string,
  { name, most }: Kind,
): { ok: true; value: number | null } | { ok: false; error: string } {
  const trimmed = raw.trim().replace(/^\$/, "");
  const label = `The ${name.toLowerCase()}`;
  if (!trimmed) return { ok: true, value: null };
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed <= 0)
    return { ok: false, error: `${label} must be greater than $0, or blank for no limit.` };
  if (parsed > most)
    return { ok: false, error: `${label} cannot exceed $${most.toLocaleString("en-US")}.` };
  return { ok: true, value: Math.round(parsed * 10000) / 10000 };
}

/** How far along its bar an amount stands: the stops are evenly spaced, and no limit is the end. */
function shareOf(amount: number | null, stops: readonly number[]): number {
  if (amount === null) return 1;
  const next = stops.findIndex((stop) => amount <= stop);
  if (next === -1) return (stops.length + 0.5) / (stops.length + 1);
  const from = stops[next - 1] ?? 0;
  const to = stops[next] ?? amount;
  return (next + (amount - from) / (to - from)) / (stops.length + 1);
}

export function SafetyTab() {
  const read = useSafety();
  return (
    <SettingsFrame tab="safety">
      {read.data ? (
        <SpendingLimits state={read.data} />
      ) : read.isError ? (
        <ReadFailed what="your spending limit" onRetry={() => void read.refetch()} />
      ) : (
        <Skeleton rows={3} />
      )}
    </SettingsFrame>
  );
}

type Caps = { hourly: number | null; daily: number | null };

function SpendingLimits({ state }: { state: SafetyState }) {
  const offline = useOffline();
  const actions = useSafetyActions();
  // What the user has set, until the engine has kept it.
  const [setting, setSetting] = useState<Caps | null>(null);
  const wanted = useRef<Caps | null>(null);
  const saving = useRef(false);
  const caps = setting ?? { hourly: state.hourly_cap_usd, daily: state.daily_cap_usd };

  // One write at a time, and a limit set while one is on its way goes after it.
  const keep = async (next: Caps) => {
    setSetting(next);
    wanted.current = next;
    if (saving.current) return;
    saving.current = true;
    let kept = true;
    while (kept && wanted.current) {
      const { hourly, daily } = wanted.current;
      wanted.current = null;
      const done = await attempt(actions.saveSpendCaps(hourly, daily));
      kept = done.ok;
      if (!done.ok) toast(notSaved(done.error, { refusals: true }));
    }
    wanted.current = null;
    saving.current = false;
    setSetting(null);
    if (kept) toast("Spending limit saved.");
  };

  return (
    <div data-ui-anchor="spending-limit" className="flex flex-col gap-3">
      <ul className={ROWS}>
        <LimitRow
          kind={HOURLY}
          label="An hour"
          spent={state.hourly_spent_usd}
          cap={caps.hourly}
          offline={offline}
          onKeep={(hourly) => void keep({ ...caps, hourly })}
        />
        <LimitRow
          kind={DAILY}
          label="A day"
          spent={state.daily_spent_usd}
          cap={caps.daily}
          offline={offline}
          onKeep={(daily) => void keep({ ...caps, daily })}
        />
      </ul>
      <p className={NOTE}>
        {offline
          ? `${NOT_ANSWERED} Changing a limit waits until Atlas is back.`
          : "New model calls pause when spending reaches either one."}
      </p>
    </div>
  );
}

function LimitRow({
  kind,
  label,
  spent,
  cap,
  offline,
  onKeep,
}: {
  kind: Kind;
  label: string;
  spent: number;
  cap: number | null;
  offline: boolean;
  onKeep: (cap: number | null) => void;
}) {
  const end = kind.stops.length + 1;
  // Where the hand has the bar, and what is being typed, until either is let go.
  const [pulled, setPulled] = useState<number | null>(null);
  const [typed, setTyped] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const walk = useRef<(() => void) | null>(null);

  const shown = pulled === null ? cap : (kind.stops[pulled - 1] ?? null);
  const share = shareOf(shown, kind.stops);
  const spentShare = shareOf(spent, kind.stops);
  const reached = cap !== null && spent >= cap;
  const stop = shown === null ? end : Math.min(end - 1, Math.max(1, Math.round(share * end)));

  const letGo = () => {
    walk.current?.();
    walk.current = null;
    if (pulled === null) return;
    setPulled(null);
    if (shown !== cap) onKeep(shown);
  };
  const keepTyped = () => {
    if (typed === null) return;
    const read = parseCap(typed, kind);
    if (!read.ok) {
      setError(read.error);
      return;
    }
    setTyped(null);
    if (read.value !== cap) onKeep(read.value);
  };
  const onType = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") keepTyped();
    if (event.key !== "Escape" || typed === null) return;
    event.preventDefault();
    setTyped(null);
    setError(null);
  };

  return (
    <li className="px-5 py-5">
      <div className="grid grid-cols-[88px_minmax(0,1fr)_104px] items-center gap-x-6 gap-y-4 max-[960px]:grid-cols-[1fr_104px]">
        <span className="flex flex-col gap-0.5">
          <b className="text-body font-medium text-ink">{label}</b>
          <span className={cn("text-meta tabular-nums", reached ? "text-warn" : "text-ink-3")}>
            {usd(spent)} spent
          </span>
        </span>
        <DotBar
          columns={45}
          rows={3}
          share={share}
          inkAt={(along, upTo) => (along < spentShare ? 0.92 : along <= upTo ? 0.34 : 0.12)}
          className={cn("max-[960px]:col-span-2 max-[960px]:row-start-2", reached && "text-warn")}
          min={1}
          max={end}
          step={1}
          value={pulled ?? stop}
          disabled={offline}
          aria-label={kind.name}
          aria-valuetext={shown === null ? "No limit" : usd(shown)}
          onChange={(event) => {
            setPulled(Number(event.currentTarget.value));
            setTyped(null);
            setError(null);
          }}
          onPointerUp={letGo}
          onKeyUp={() => {
            walk.current?.();
            walk.current = after(WALK_MS, letGo);
          }}
          onBlur={letGo}
        />
        <input
          type="text"
          inputMode="decimal"
          aria-label={`${kind.name} in dollars`}
          aria-invalid={error ? true : undefined}
          value={typed ?? (shown === null ? "" : usd(shown))}
          disabled={offline}
          placeholder="No limit"
          onChange={(event) => {
            setTyped(event.target.value);
            setError(null);
          }}
          onKeyDown={onType}
          onBlur={keepTyped}
          className={cn(
            FIELD_LOOK,
            "h-9 w-full px-3 text-right text-body font-medium tabular-nums",
          )}
        />
      </div>
      {error && (
        <p role="alert" className="m-0 pt-3 text-meta text-warn">
          {error}
        </p>
      )}
    </li>
  );
}
