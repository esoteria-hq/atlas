// Waterfall status strips inside Settings › Models › Language's ActiveLanguageBar.
import { clockAt } from "../../../shared/clock-words";
import type { AtPlanLimit, ModelKeyView } from "../../../contract/generated";
import { Button } from "../../components/ui/button";
import { PLAN_PROGRAM } from "./PlanAccount";

const BACKUP_WORDS: Record<AtPlanLimit, (primary: string) => string> = {
  switch: (primary) => `Automatic $0 fallback when ${primary} hits its usage limit.`,
  wait: () => "Used only in a chat where you pick one of its models.",
  ask: (primary) => `Offered when ${primary} hits its usage limit.`,
};

function formatReset(epochSeconds: number | null | undefined): string {
  return epochSeconds ? ` (resets at ${clockAt(epochSeconds * 1000)})` : "";
}

export function SubscriptionFallbackBar({
  shown,
  busy,
  offline,
  onSwap,
  onRevokePaid,
}: {
  shown: ModelKeyView;
  busy: boolean;
  offline: boolean;
  onSwap: () => void;
  onRevokePaid: () => void;
}) {
  const waterfall = shown.waterfall;
  const backup = waterfall?.backup ?? null;
  const activeFallback = waterfall?.active_fallback ?? null;
  const paidFallback = waterfall?.paid_fallback ?? null;
  if (!backup && !paidFallback) return null;

  const primaryLabel = shown.subscription ? PLAN_PROGRAM[shown.subscription.name].plan : "";
  const backupLabel = backup ? PLAN_PROGRAM[backup.name].plan : "";
  const paidProvider = paidFallback
    ? (shown.providers.find((p) => p.name === paidFallback.provider)?.shown ??
      paidFallback.provider)
    : "";

  return (
    <>
      {backup && (
        <div
          data-ui-anchor="subscription-waterfall"
          className="flex flex-wrap items-center justify-between gap-3 border-t border-hair-2 px-4 py-2.5"
        >
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="text-meta font-medium text-ink-2">
              {activeFallback
                ? `Using ${PLAN_PROGRAM[activeFallback.active].plan} while ${PLAN_PROGRAM[activeFallback.primary].plan} resets${formatReset(activeFallback.resets_at)}`
                : `Backup subscription · ${backup.model ? `${backupLabel} · ${backup.model}` : backupLabel}`}
            </span>
            <span className="text-faint text-ink-3">
              {activeFallback
                ? `Atlas will automatically return to ${PLAN_PROGRAM[activeFallback.primary].plan} once its limit resets.`
                : BACKUP_WORDS[waterfall?.at_limit ?? "switch"](primaryLabel)}
            </span>
          </div>
          {!shown.subscription?.in_config && (
            <Button size="sm" variant="quiet" disabled={busy || offline} onClick={onSwap}>
              Swap
            </Button>
          )}
        </div>
      )}
      {paidFallback && (
        <div
          data-ui-anchor="paid-fallback-active"
          className="flex flex-wrap items-center justify-between gap-3 border-t border-hair-2 px-4 py-2.5"
        >
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="text-meta font-medium text-ink-2">
              Paid fallback active · {paidProvider} · {paidFallback.model}
            </span>
            <span className="text-faint text-ink-3">
              Approved while subscriptions reset{formatReset(paidFallback.approved_until)}. Atlas
              returns to your subscription automatically.
            </span>
          </div>
          <Button size="sm" variant="quiet" disabled={busy || offline} onClick={onRevokePaid}>
            Stop using key
          </Button>
        </div>
      )}
    </>
  );
}
