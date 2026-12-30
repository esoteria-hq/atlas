// The composer's ring: how full the chat's context is, or the user's plan once it is nearly used
// up; opened, that and what is left of every plan.
import { clockAt } from "../../../shared/clock-words";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type {
  ModelKeyUsageView,
  ModelKeyView,
  UsagePlan,
  PlanUsageView,
  SubscriptionName,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { type HealthAlert, useHealth } from "../../api/health";
import { modelKeyQuery } from "../../api/model-key";
import {
  isNearlyUsedUp,
  isUsedUp,
  PLAN_NAME,
  planAnswering,
  planNamed,
  tightest,
  usedWords,
  usePlanUsage,
} from "../../api/plan-usage";
import { Meter, PlanLimits } from "../../components/plan-limits";
import { Button } from "../../components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "../../components/ui/popover";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";

const RING_RADIUS = 6.5;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

export interface ChatContextUsage {
  readonly usedTokens: number;
  readonly budgetTokens: number;
  readonly percent: number;
  readonly measured: boolean;
}

interface LimitSignal {
  readonly progress: number;
  readonly providerLabel: string;
  readonly headline: string;
  readonly detail: string | null;
  readonly resetLabel: string | null;
}

interface UsageRingModel {
  readonly progress: number;
  readonly limited: boolean;
  readonly title: string;
  readonly context: ChatContextUsage | null;
  readonly limit: LimitSignal | null;
}

/** From this full on, the ring shows without being looked for. */
const WORTH_SAYING = 0.5;

export function ComposerUsageRing({
  placement = "above",
  context = null,
  runsOn = null,
  program = null,
}: {
  placement?: "above" | "below";
  context?: ChatContextUsage | null;
  /** The plan this chat was switched to, when the user picked a model of its own for it. */
  runsOn?: SubscriptionName | null;
  /** The plan of the coding program that works in this chat; "unknown" for one that runs on none
   * Atlas can read. */
  program?: UsagePlan | "unknown" | null;
}) {
  const engine = useEngine();
  const [open, setOpen] = useState(false);
  const nowMs = useNow(60_000);

  const keyQuery = useQuery(modelKeyQuery(engine));
  const healthQuery = useHealth();
  const programs = program === null || program === "unknown" ? [] : [program];
  const usage = usePlanUsage(programs);

  const plans = plansShown(usage, programs[0] ?? null);
  const atLimit = keyQuery.data?.waterfall?.at_limit;
  const inUse = program === "unknown" ? null : (program ?? planAnswering(plans, runsOn, atLimit));
  const model = buildUsageModel({
    keyView: keyQuery.data,
    context,
    health: healthQuery.data ?? null,
    plan: plans.find((each) => each.name === inUse),
    nowMs,
  });
  if (!model) return null;

  const dashOffset = RING_CIRCUMFERENCE * (1 - model.progress);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          data-raw="chip"
          data-usage-ring=""
          aria-label="Usage"
          title={model.title}
          className={cn(
            "grid size-8 flex-none place-items-center rounded-full text-ink-2 transition-[color,background-color,opacity] duration-[220ms] hover:bg-paper-3 hover:text-ink focus-visible:opacity-100",
            // Every box has the same five things in it; how full the chat is joins them once it
            // matters, or under the pointer and by Tab.
            !model.limited &&
              model.progress < WORTH_SAYING &&
              "opacity-0 group-hover/ask:opacity-100",
            open && "bg-paper-3 text-ink opacity-100",
          )}
        >
          <svg width={18} height={18} viewBox="0 0 18 18" aria-hidden="true">
            <circle
              cx="9"
              cy="9"
              r={RING_RADIUS}
              fill="none"
              strokeWidth="1.75"
              className="stroke-hair"
            />
            <circle
              cx="9"
              cy="9"
              r={RING_RADIUS}
              fill="none"
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeDasharray={RING_CIRCUMFERENCE}
              strokeDashoffset={dashOffset}
              transform="rotate(-90 9 9)"
              className={model.limited ? "stroke-rec" : "stroke-ink"}
            />
          </svg>
        </button>
      </PopoverTrigger>
      <PopoverContent
        aria-label="Usage details"
        side={placement === "below" ? "bottom" : "top"}
        align="end"
        sideOffset={8}
        className="flex max-h-(--radix-popover-content-available-height) w-[280px] flex-col gap-3 overflow-y-auto border border-hair-2 p-3 text-left"
      >
        {model.context && (
          <div className="flex flex-col gap-1.5">
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-meta font-medium text-ink">Context</span>
              <span className="text-meta text-ink-2">{formatContextSummary(model.context)}</span>
            </div>
            <Meter label="Context" percent={model.context.percent} />
            <span className="text-faint text-ink-3">
              {model.context.measured
                ? "Measured from the last response."
                : "Estimated from this chat."}
            </span>
          </div>
        )}

        {model.limit && (
          <div
            className={cn("flex flex-col gap-2", model.context && "border-t border-hair-2 pt-3")}
          >
            <div className="flex flex-col gap-0.5">
              <span className="text-[0.6875rem] font-medium tracking-[0.02em] text-ink-3">
                {model.limit.providerLabel}
              </span>
              <span className="text-meta font-medium text-ink">{model.limit.headline}</span>
              {model.limit.detail && (
                <span className="text-faint text-ink-3">{model.limit.detail}</span>
              )}
            </div>
            {model.limit.resetLabel && (
              <div className="border-t border-hair-2 pt-2 text-faint text-ink-2">
                {model.limit.resetLabel}
              </div>
            )}
          </div>
        )}

        {plans.map((plan, index) => (
          <section
            key={`${plan.name}:${plan.role}`}
            aria-label={`${PLAN_NAME[plan.name]} plan`}
            className={cn(
              "flex flex-col gap-2",
              (index > 0 || model.context || model.limit) && "border-t border-hair-2 pt-3",
            )}
          >
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-meta font-medium text-ink">{PLAN_NAME[plan.name]} plan</span>
              <span className="text-faint text-ink-3">
                {plan.name === inUse ? "In use" : plan.role === "backup" ? "Backup" : null}
              </span>
            </div>
            <PlanLimits plan={plan} />
          </section>
        ))}

        {usage?.key && (
          <div className="flex items-baseline justify-between gap-3 border-t border-hair-2 pt-3 text-faint">
            <span className="text-ink-2">{usage.key.shown} key, last 24 hours</span>
            <span className="text-ink">{spendWords(usage.key)}</span>
          </div>
        )}

        {plans.length > 0 && <PlansKey />}
      </PopoverContent>
    </Popover>
  );
}

function PlansKey() {
  const navigator = useNavigator();
  return (
    <Button
      size="sm"
      variant="quiet"
      className="self-start"
      onClick={() => navigator.go("settings", { tab: "model" })}
    >
      Plans and models
    </Button>
  );
}

/** The plans to show, the coding program's own first; one read twice, by the chats' sign-in and the
 * program's, shows once. */
function plansShown(
  usage: ModelKeyUsageView | undefined,
  program: UsagePlan | null,
): PlanUsageView[] {
  const all = usage?.plans ?? [];
  const own = planNamed(all, program);
  return [
    ...(own ? [own] : []),
    ...all.filter((each) => each.name !== program && each.role !== "program"),
  ];
}

function spendWords(key: NonNullable<ModelKeyUsageView["key"]>): string {
  const spent = `$${key.today_usd.toFixed(2)}`;
  return key.daily_cap_usd === null ? spent : `${spent} of $${key.daily_cap_usd.toFixed(2)}`;
}

function buildUsageModel({
  keyView,
  context,
  health,
  plan,
  nowMs,
}: {
  keyView: ModelKeyView | undefined;
  context: ChatContextUsage | null;
  health: HealthAlert | null;
  plan: PlanUsageView | undefined;
  nowMs: number;
}): UsageRingModel | null {
  const activeContext = context && context.usedTokens > 0 ? context : null;
  // Another plan's limit is no news in a chat that runs on one with room.
  const hasRoom = plan !== undefined && !isUsedUp(plan);
  const limit = buildLimitSignal(keyView, hasRoom ? null : health, nowMs / 1000, hasRoom);
  const nearest = tightest(plan);
  if (!limit && !activeContext && !nearest) return null;

  if (limit) {
    return {
      progress: limit.progress,
      limited: true,
      title: limit.headline,
      context: activeContext,
      limit,
    };
  }

  // Running out of the plan stops the work; a full context only shortens it. The plan comes first
  // once it is nearly used up, and stands alone before a chat has any context.
  if (plan && nearest && (!activeContext || isNearlyUsedUp(nearest))) {
    return {
      progress: Math.min(1, Math.max(0.02, nearest.used_percent / 100)),
      limited: nearest.used_percent >= 100,
      title: `${PLAN_NAME[plan.name]} ${nearest.label.toLowerCase()}: ${usedWords(nearest)}`,
      context: activeContext,
      limit: null,
    };
  }

  if (!activeContext) return null;
  return {
    progress: Math.min(1, Math.max(0.02, activeContext.percent / 100)),
    limited: false,
    title: `Context: ${formatContextSummary(activeContext)}`,
    context: activeContext,
    limit: null,
  };
}

function buildLimitSignal(
  keyView: ModelKeyView | undefined,
  health: HealthAlert | null,
  nowSec: number,
  hasRoom: boolean,
): LimitSignal | null {
  const waterfall = keyView?.waterfall;
  const activeFallback = waterfall?.active_fallback ?? null;
  const paidFallback = waterfall?.paid_fallback ?? null;
  const limitedUntil =
    waterfall?.limited_until && waterfall.limited_until > nowSec ? waterfall.limited_until : null;
  const healthLimit =
    health?.kind === "model" &&
    (health.modelKind === "plan_limit" || health.modelKind === "allowance_used")
      ? health
      : null;

  const providerLabel = providerLabelOf(keyView);

  if (healthLimit) {
    const resetAt = healthLimit.resetsAt ?? limitedUntil;
    return {
      progress: 1,
      providerLabel,
      headline: healthLimit.text,
      detail: healthLimit.detail || null,
      resetLabel: resetAt ? formatReset(resetAt, nowSec) : null,
    };
  }

  if (activeFallback) {
    const primary = PLAN_NAME[activeFallback.primary];
    const active = PLAN_NAME[activeFallback.active];
    return {
      progress: 0.85,
      providerLabel: `${active} backup`,
      headline: `Using ${active} while ${primary} resets`,
      detail: `Atlas returns to ${primary} automatically.`,
      resetLabel: activeFallback.resets_at ? formatReset(activeFallback.resets_at, nowSec) : null,
    };
  }

  if (paidFallback) {
    const paidName =
      keyView?.providers.find((item) => item.name === paidFallback.provider)?.shown ??
      paidFallback.provider;
    return {
      progress: 0.9,
      providerLabel: `${paidName} key`,
      headline: "Paid fallback active",
      detail: "Using your saved API key while subscriptions reset.",
      resetLabel: formatReset(paidFallback.approved_until, nowSec),
    };
  }

  if (limitedUntil && !hasRoom) {
    return {
      progress: 1,
      providerLabel,
      headline: "Usage limit reached",
      detail: "Waiting for your plan limit to reset.",
      resetLabel: formatReset(limitedUntil, nowSec),
    };
  }

  return null;
}

function formatCompactTokens(tokens: number): string {
  if (tokens >= 1_000_000) {
    return `${(tokens / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  }
  if (tokens >= 1_000) {
    const decimals = tokens < 100_000 ? 1 : 0;
    return `${(tokens / 1_000).toFixed(decimals).replace(/\.0$/, "")}k`;
  }
  return String(tokens);
}

function formatContextSummary(context: ChatContextUsage): string {
  return `${formatCompactTokens(context.usedTokens)}/${formatCompactTokens(context.budgetTokens)} (${context.percent}%)`;
}

function providerLabelOf(view: ModelKeyView | undefined): string {
  if (!view) return "AI usage";
  if (view.subscription) return `${PLAN_NAME[view.subscription.name]} plan`;
  if (view.use === "claude-subscription") return "Claude plan";
  if (view.use === "chatgpt-subscription") return "ChatGPT plan";
  if (view.provider) {
    return view.providers.find((item) => item.name === view.provider)?.shown ?? view.provider;
  }
  if (view.use === "atlas-key") return "Atlas";
  return "AI usage";
}

function formatReset(epochSeconds: number, nowSeconds: number): string {
  const remainingMinutes = Math.max(1, Math.ceil((epochSeconds - nowSeconds) / 60));
  const at = clockAt(epochSeconds * 1000);
  if (remainingMinutes < 60) return `Resets in ${remainingMinutes}m (${at})`;
  const hours = Math.floor(remainingMinutes / 60);
  const mins = remainingMinutes % 60;
  return mins > 0 ? `Resets in ${hours}h ${mins}m (${at})` : `Resets in ${hours}h (${at})`;
}
