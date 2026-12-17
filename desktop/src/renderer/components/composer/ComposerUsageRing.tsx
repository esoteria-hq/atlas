// The composer's usage ring: how much of the model's allowance is gone, drawn as an 18px ring with
// no words beside it. Its popover says each live window a ChatGPT or Claude plan reported (used,
// and when it resets), Atlas AI's weekly allowance, and the tokens and spend Atlas recorded.
import { Popover } from "radix-ui";
import { useState } from "react";
import type {
  ModelKeyUsageView,
  ModelUsageTotalsView,
  ModelUsageWindowView,
  PlanView,
} from "../../../contract/generated";
import { useModelUsage } from "../../api/model-usage";
import { usePlan } from "../../api/plan";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { Button } from "../ui/button";

const RADIUS = 7;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
const HOUR_MS = 3_600_000;

const TOKENS = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const DOLLARS = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function ComposerUsageRing({ sessionId = null }: { sessionId?: string | null }) {
  const usage = useModelUsage(sessionId).data;
  if (!usage) return null;
  if (usage.use === "atlas-key") return <AtlasRing usage={usage} />;
  return <UsageRing usage={usage} plan={null} />;
}

/** Atlas AI's ring also reads the Plan, whose weekly allowance it runs on. */
function AtlasRing({ usage }: { usage: ModelKeyUsageView }) {
  const plan = usePlan().data ?? null;
  return <UsageRing usage={usage} plan={plan} />;
}

function UsageRing({ usage, plan }: { usage: ModelKeyUsageView; plan: PlanView | null }) {
  const navigator = useNavigator();
  const [open, setOpen] = useState(false);
  const used = usedShare(usage, plan);
  const atlas = usage.use === "atlas-key";
  const full = used >= 0.9;
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label="Model usage"
          title="Model usage"
          data-used={Math.round(used * 100)}
        >
          <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" className="-rotate-90">
            <circle
              cx="9"
              cy="9"
              r={RADIUS}
              fill="none"
              strokeWidth="2"
              className="stroke-hair-2"
            />
            {used > 0 && (
              <circle
                cx="9"
                cy="9"
                r={RADIUS}
                fill="none"
                strokeWidth="2"
                strokeLinecap="round"
                strokeDasharray={`${CIRCUMFERENCE * used} ${CIRCUMFERENCE}`}
                className={full ? "stroke-ink" : "stroke-ink-2"}
              />
            )}
          </svg>
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="end"
          sideOffset={6}
          aria-label="Model usage"
          className="z-61 flex w-[300px] flex-col gap-3 rounded-inset bg-paper p-3 shadow-pop"
        >
          <p className="m-0 text-meta font-medium text-ink">{heading(usage)}</p>
          {atlas ? <Allowance plan={plan} usage={usage} /> : <Windows usage={usage} />}
          <Recorded
            usage={usage}
            spend={usage.use !== "chatgpt-subscription" && usage.use !== "claude-subscription"}
          />
          <div className="h-px bg-hair-2" />
          <button
            type="button"
            className="h-7 text-left text-faint text-ink-2 outline-none hover:text-ink focus-visible:text-ink focus-visible:underline"
            onClick={() => {
              setOpen(false);
              navigator.go("settings", { tab: atlas ? "billing" : "model" });
            }}
          >
            {atlas ? "Billing & usage →" : "Model settings →"}
          </button>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** The ring's fill, 0 to 1: the fullest live window, or all of it once a limit is reached. */
function usedShare(usage: ModelKeyUsageView, plan: PlanView | null): number {
  if (usage.limit != null) return 1;
  if (usage.use === "atlas-key") return plan?.plan === "full" || plan?.plan === "locked" ? 1 : 0;
  const highest = Math.max(0, ...(usage.windows ?? []).map((each) => each.used_percent));
  return Math.min(1, highest / 100);
}

function heading(usage: ModelKeyUsageView): string {
  const plan = usage.source.subscription_plan ? ` (${usage.source.subscription_plan})` : "";
  if (usage.use === "chatgpt-subscription") return `ChatGPT plan${plan}`;
  if (usage.use === "claude-subscription") return `Claude plan${plan}`;
  if (usage.use === "atlas-key") return "Atlas AI";
  return usage.source.provider ? `Your ${usage.source.provider} key` : "Your API key";
}

function Windows({ usage }: { usage: ModelKeyUsageView }) {
  const now = useNow(60_000);
  const windows = usage.windows ?? [];
  if (windows.length === 0)
    return <p className="m-0 text-faint text-ink-3">Live quota appears after your next reply.</p>;
  return (
    <ul className="m-0 flex list-none flex-col gap-2.5 p-0" aria-label="Plan limits">
      {windows.map((limit) => (
        <Window key={limit.key} limit={limit} now={now} />
      ))}
      {usage.limit?.message && <li className="text-faint text-ink-2">{usage.limit.message}</li>}
    </ul>
  );
}

function Window({ limit, now }: { limit: ModelUsageWindowView; now: number }) {
  const percent = Math.max(0, Math.min(100, Math.round(limit.used_percent)));
  const resets = limit.resets_at ? ` · resets ${resetWords(limit.resets_at * 1000, now)}` : "";
  const status =
    limit.status === "reached"
      ? " · Limit reached"
      : limit.status === "warning"
        ? " · Nearly used up"
        : "";
  return (
    <li className="flex flex-col gap-1" data-status={limit.status}>
      <span className="text-faint text-ink-2">
        {`${limit.label}: ${percent}% used${resets}${status}`}
      </span>
      <span
        role="progressbar"
        aria-label={limit.label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="block h-1 overflow-hidden rounded-full bg-paper-3"
      >
        <span
          className={limit.status === "ok" ? "block h-full bg-ink-3" : "block h-full bg-ink"}
          style={{ width: `${percent}%` }}
        />
      </span>
    </li>
  );
}

function Allowance({ plan, usage }: { plan: PlanView | null; usage: ModelKeyUsageView }) {
  const full = usage.limit != null || plan?.plan === "full" || plan?.plan === "locked";
  const kind = plan?.kind === "paid" ? "Paid plan" : plan?.kind === "free" ? "Free plan" : null;
  return (
    <div className="flex flex-col gap-1">
      <span className="text-faint text-ink-2">
        {full ? "Weekly allowance used up" : "Weekly allowance available"}
        {kind ? ` · ${kind}` : ""}
      </span>
      {usage.limit?.message && <span className="text-faint text-ink-3">{usage.limit.message}</span>}
    </div>
  );
}

function Recorded({ usage, spend }: { usage: ModelKeyUsageView; spend: boolean }) {
  const rows: [string, ModelUsageTotalsView][] = [
    ["Today", usage.today],
    ["7 days", usage.week],
    ...(usage.session ? [["This chat", usage.session] as [string, ModelUsageTotalsView]] : []),
  ];
  return (
    <dl
      className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-faint"
      aria-label="Recorded usage"
    >
      {rows.map(([label, totals]) => (
        <div key={label} className="contents">
          <dt className="text-ink-3">{label}</dt>
          <dd className="m-0 text-right text-ink-2 tabular-nums">{totalsWords(totals, spend)}</dd>
        </div>
      ))}
    </dl>
  );
}

function totalsWords(totals: ModelUsageTotalsView, spend: boolean): string {
  // Cached tokens are a part of the input the provider read again, so they aren't added twice.
  const tokens = (totals.input_tokens ?? 0) + (totals.output_tokens ?? 0);
  const words = `${TOKENS.format(tokens)} tokens`;
  if (!spend) return words;
  const cost = totals.cost_usd ?? 0;
  return `${words} · ${cost > 0 && cost < 0.01 ? "<$0.01" : DOLLARS.format(cost)}`;
}

/** "in 2h 14m" within a day, else the weekday it resets on ("Fri"). */
function resetWords(at: number, now: number): string {
  const left = Math.max(0, at - now);
  if (left < 24 * HOUR_MS) {
    const hours = Math.floor(left / HOUR_MS);
    const minutes = Math.floor((left % HOUR_MS) / 60_000);
    return hours > 0 ? `in ${hours}h ${minutes}m` : `in ${Math.max(1, minutes)}m`;
  }
  return new Date(at).toLocaleDateString("en-US", { weekday: "short" });
}
