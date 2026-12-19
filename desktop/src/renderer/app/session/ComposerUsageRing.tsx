// Conditional 18px circular usage ring and popover for the Design 1 composer toolbar.
import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { CostReadResult, ModelKeyView, SubscriptionName } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { type HealthAlert, useHealth } from "../../api/health";
import { modelKeyQuery, profileCostsQuery } from "../../api/model-key";
import { useDismiss } from "../../lib/use-dismiss";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";

const RING_RADIUS = 6.5;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

const PLAN_NAME: Record<SubscriptionName, string> = {
  claude: "Claude",
  chatgpt: "ChatGPT",
};

interface UsageRingModel {
  readonly progress: number;
  readonly limited: boolean;
  readonly providerLabel: string;
  readonly headline: string;
  readonly detail: string | null;
  readonly resetLabel: string | null;
  readonly spendLabel: string | null;
  readonly tokensLabel: string | null;
}

export function ComposerUsageRing({ placement = "above" }: { placement?: "above" | "below" }) {
  const engine = useEngine();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const nowMs = useNow(60_000);

  const keyQuery = useQuery(modelKeyQuery(engine));
  const costQuery = useQuery(profileCostsQuery(engine));
  const healthQuery = useHealth();

  useDismiss(open, rootRef, () => setOpen(false));

  const model = buildUsageModel(keyQuery.data, costQuery.data, healthQuery.data ?? null, nowMs);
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
        title={model.headline}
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
          <div className="flex flex-col gap-0.5">
            <span className="text-[0.6875rem] font-medium tracking-[0.02em] text-ink-3">
              {model.providerLabel}
            </span>
            <span className="text-meta font-medium text-ink">{model.headline}</span>
            {model.detail && <span className="text-faint text-ink-3">{model.detail}</span>}
          </div>

          {model.resetLabel && (
            <div className="border-t border-hair-2 pt-2 text-faint text-ink-2 tabular-nums">
              {model.resetLabel}
            </div>
          )}

          {(model.spendLabel || model.tokensLabel) && (
            <div className="flex flex-col gap-1 border-t border-hair-2 pt-2 text-faint text-ink-3 tabular-nums">
              {model.spendLabel && (
                <div className="flex items-center justify-between gap-2">
                  <span>Recorded spend</span>
                  <span className="font-medium text-ink-2">{model.spendLabel}</span>
                </div>
              )}
              {model.tokensLabel && (
                <div className="flex items-center justify-between gap-2">
                  <span>Tokens</span>
                  <span className="text-ink-2">{model.tokensLabel}</span>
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
  cost: CostReadResult | undefined,
  health: HealthAlert | null,
  nowMs: number,
): UsageRingModel | null {
  const nowSec = nowMs / 1000;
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

  const input = cost?.input_tokens ?? 0;
  const output = cost?.output_tokens ?? 0;
  const totalTokens = input + output;
  const billed = cost?.model_billed_usd ?? 0;
  const hasUsage = billed > 0 || totalTokens > 0;
  const hasLimitSignal =
    activeFallback !== null ||
    paidFallback !== null ||
    limitedUntil !== null ||
    healthLimit !== null;

  if (!hasLimitSignal && !hasUsage) return null;

  const providerLabel = providerLabelOf(keyView);
  const spendLabel = billed > 0 ? `$${billed.toFixed(4)}` : null;
  const tokensLabel =
    totalTokens > 0
      ? `${input.toLocaleString("en-US")} in · ${output.toLocaleString("en-US")} out`
      : null;

  if (healthLimit) {
    const resetAt = healthLimit.resetsAt ?? limitedUntil;
    return {
      progress: 1,
      limited: true,
      providerLabel,
      headline: healthLimit.text,
      detail: healthLimit.detail || null,
      resetLabel: resetAt ? formatReset(resetAt, nowSec) : null,
      spendLabel,
      tokensLabel,
    };
  }

  if (activeFallback) {
    const primary = PLAN_NAME[activeFallback.primary];
    const active = PLAN_NAME[activeFallback.active];
    return {
      progress: 0.85,
      limited: true,
      providerLabel: `${active} backup`,
      headline: `Using ${active} while ${primary} resets`,
      detail: `Atlas returns to ${primary} automatically.`,
      resetLabel: activeFallback.resets_at ? formatReset(activeFallback.resets_at, nowSec) : null,
      spendLabel,
      tokensLabel,
    };
  }

  if (paidFallback) {
    const paidName =
      keyView?.providers.find((item) => item.name === paidFallback.provider)?.shown ??
      paidFallback.provider;
    return {
      progress: 0.9,
      limited: true,
      providerLabel: `${paidName} key`,
      headline: "Paid fallback active",
      detail: "Using your saved API key while subscriptions reset.",
      resetLabel: formatReset(paidFallback.approved_until, nowSec),
      spendLabel,
      tokensLabel,
    };
  }

  if (limitedUntil) {
    return {
      progress: 1,
      limited: true,
      providerLabel,
      headline: "Usage limit reached",
      detail: "Waiting for your plan limit to reset.",
      resetLabel: formatReset(limitedUntil, nowSec),
      spendLabel,
      tokensLabel,
    };
  }

  const progress =
    totalTokens > 0
      ? Math.min(0.9, Math.max(0.18, Math.log10(totalTokens + 10) / 7))
      : Math.min(0.9, Math.max(0.2, Math.log10(billed * 100 + 1) / 3));

  return {
    progress,
    limited: false,
    providerLabel,
    headline: spendLabel
      ? `${spendLabel} recorded`
      : `${totalTokens.toLocaleString("en-US")} tokens`,
    detail: null,
    resetLabel: null,
    spendLabel,
    tokensLabel,
  };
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
