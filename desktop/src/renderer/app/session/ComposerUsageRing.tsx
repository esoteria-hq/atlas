// Conditional 18px circular context-window and plan-limit ring for the Design 1 composer toolbar.
import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { ModelKeyView, SubscriptionName } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { type HealthAlert, useHealth } from "../../api/health";
import { modelKeyQuery } from "../../api/model-key";
import { useDismiss } from "../../lib/use-dismiss";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";

const RING_RADIUS = 6.5;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

const PLAN_NAME: Record<SubscriptionName, string> = {
  claude: "Claude",
  chatgpt: "ChatGPT",
};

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

export function ComposerUsageRing({
  placement = "above",
  context = null,
}: {
  placement?: "above" | "below";
  context?: ChatContextUsage | null;
}) {
  const engine = useEngine();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const nowMs = useNow(60_000);

  const keyQuery = useQuery(modelKeyQuery(engine));
  const healthQuery = useHealth();

  useDismiss(open, rootRef, () => setOpen(false));

  const model = buildUsageModel(keyQuery.data, context, healthQuery.data ?? null, nowMs);
  if (!model) return null;

  const dashOffset = RING_CIRCUMFERENCE * (1 - model.progress);

  return (
    <div ref={rootRef} data-usage-ring="" className="relative flex-none">
      <button
        type="button"
        data-raw="chip"
        aria-label="Usage"
        aria-expanded={open}
        aria-haspopup="dialog"
        title={model.title}
        onClick={() => setOpen((was) => !was)}
        className={cn(
          "grid size-8 place-items-center rounded-full text-ink-2 transition-colors hover:bg-paper-3 hover:text-ink",
          open && "bg-paper-3 text-ink",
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

      {open && (
        <div
          role="dialog"
          aria-label="Usage details"
          className={cn(
            "absolute right-0 z-50 flex w-[256px] flex-col gap-2 rounded-inset border border-hair-2 bg-paper-2 p-3 text-left shadow-pop",
            placement === "below" ? "top-full mt-2" : "bottom-full mb-2",
          )}
        >
          {model.context && (
            <div className="flex flex-col gap-1.5">
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-meta font-medium text-ink">Context</span>
                <span className="text-meta text-ink-2 tabular-nums">
                  {formatContextSummary(model.context)}
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-paper-3">
                <div
                  className={cn("h-full rounded-full", model.limited ? "bg-rec" : "bg-ink")}
                  style={{ width: `${Math.min(100, Math.max(2, model.context.percent))}%` }}
                />
              </div>
              <span className="text-faint text-ink-3">
                {model.context.measured
                  ? "Measured from the last response."
                  : "Estimated from this chat."}
              </span>
            </div>
          )}

          {model.limit && (
            <div
              className={cn("flex flex-col gap-2", model.context && "border-t border-hair-2 pt-2")}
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
                <div className="border-t border-hair-2 pt-2 text-faint text-ink-2 tabular-nums">
                  {model.limit.resetLabel}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function buildUsageModel(
  keyView: ModelKeyView | undefined,
  context: ChatContextUsage | null,
  health: HealthAlert | null,
  nowMs: number,
): UsageRingModel | null {
  const activeContext = context && context.usedTokens > 0 ? context : null;
  const limit = buildLimitSignal(keyView, health, nowMs / 1000);
  if (!limit && !activeContext) return null;

  if (limit) {
    return {
      progress: limit.progress,
      limited: true,
      title: limit.headline,
      context: activeContext,
      limit,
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

  if (limitedUntil) {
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
  const at = new Date(epochSeconds * 1000).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });
  if (remainingMinutes < 60) return `Resets in ${remainingMinutes}m (${at})`;
  const hours = Math.floor(remainingMinutes / 60);
  const mins = remainingMinutes % 60;
  return mins > 0 ? `Resets in ${hours}h ${mins}m (${at})` : `Resets in ${hours}h (${at})`;
}
