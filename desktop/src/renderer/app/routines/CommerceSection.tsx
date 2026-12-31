// Commerce on Routines' lane: active deliveries, price/restock/reorder watches, and monthly
// savings.
import type { CommerceWatchKind, WatchView } from "../../../contract/generated";
import { Money } from "../../components/book-mark";
import { CardProblem } from "../../components/card-frame";
import type { IconName } from "../../components/icon";
import { Plate } from "../../components/plate";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { cn } from "../../lib/utils";
import { useCommerceTracking } from "../../store/commerce";
import { bareSaving } from "../../lib/words";
import { CardGroup } from "./CardGroup";
import { ShipmentCardView } from "../cards/ShipmentCard";

const WATCH_KIND_LABELS: Record<CommerceWatchKind, string> = {
  price_drop: "Price drop",
  restock: "Restock",
  buy_then: "Buy then",
  subscription_trial: "Trial watch",
};

const WATCH_ICON: Record<CommerceWatchKind, IconName> = {
  price_drop: "tag",
  restock: "reload",
  buy_then: "card",
  subscription_trial: "clock",
};

function formatRenewDate(epochSeconds: number): string {
  return new Date(epochSeconds * 1000).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

function WatchStatusPill({ status }: { status: WatchView["status"] }) {
  switch (status) {
    case "paused_over_ceiling":
      return (
        <span className="inline-flex flex-none items-center rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2">
          Paused · over ceiling
        </span>
      );
    case "paused":
      return (
        <span className="inline-flex flex-none items-center rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2">
          Paused
        </span>
      );
    case "expired":
      return (
        <span className="inline-flex flex-none items-center rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2">
          Expired
        </span>
      );
    case "triggered":
    case "completed":
      return (
        <span className="inline-flex flex-none items-center rounded-[6px] bg-paper-2 px-2 py-0.5 text-faint font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]">
          {status === "triggered" ? "Triggered" : "Completed"}
        </span>
      );
    case "active":
      return null;
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

function WatchRow({
  watch,
  busy,
  onToggle,
  onDelete,
}: {
  watch: WatchView;
  busy: boolean;
  onToggle: (active: boolean) => void;
  onDelete: () => void;
}) {
  const active = watch.status === "active";
  const immutable = watch.status === "completed" || watch.status === "expired";
  const details = [
    watch.merchant,
    watch.current_display ? `Now ${watch.current_display}` : null,
    watch.target_display ? `Target ${watch.target_display}` : null,
    watch.ceiling_display ? `Ceiling ${watch.ceiling_display}` : null,
    watch.seller_lock ? `Seller ${watch.seller_lock}` : null,
    watch.renew_at && watch.renew_at > 0 ? `Renews ${formatRenewDate(watch.renew_at)}` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <li
      data-commerce-watch={watch.id}
      data-walk-item={active ? "pine" : ""}
      className="flex w-[264px] flex-none list-none"
    >
      <div className="routine-card leaf">
        <div className="routine-head">
          <Plate icon={WATCH_ICON[watch.kind]} size="m" light={active ? undefined : null} />
          <Switch
            on={active}
            disabled={busy || immutable}
            onFlip={() => onToggle(!active)}
            label={watch.title}
          />
        </div>
        <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-1 overflow-y-auto">
          <span
            className={cn("text-row leading-[1.3] font-medium text-ink", !active && "text-ink-3")}
          >
            {watch.title}
          </span>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex flex-none items-center rounded-[6px] bg-paper px-2 py-0.5 text-faint text-ink-2">
              {WATCH_KIND_LABELS[watch.kind]}
            </span>
            <WatchStatusPill status={watch.status} />
            {(watch.savings_minor ?? 0) > 0 && (
              <Money book="save" figure={bareSaving(watch.savings_display ?? "")} word />
            )}
          </div>
          {details && <span className="text-meta text-ink-3">{details}</span>}
          {watch.last_note && <span className="text-meta text-ink-2">{watch.last_note}</span>}
        </div>
        <div className="routine-foot">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={busy}
            aria-label={`Remove ${watch.title}`}
            onClick={onDelete}
          >
            Remove
          </Button>
        </div>
      </div>
    </li>
  );
}

export function CommerceSection() {
  const {
    deliveries,
    watches,
    monthlySavingsMinor,
    monthlySavingsDisplay,
    pendingIds,
    problem,
    toggleWatch,
    deleteWatch,
  } = useCommerceTracking();

  if (deliveries.length === 0 && watches.length === 0) return null;

  const savingsPill =
    monthlySavingsMinor > 0 ? (
      <span className="inline-flex items-center gap-1 text-faint text-ink-2">
        <Money book="save" figure={monthlySavingsDisplay} done word /> this month
      </span>
    ) : null;

  return (
    <>
      {deliveries.length > 0 && (
        <CardGroup name="Deliveries" count={deliveries.length} keys={savingsPill}>
          {deliveries.map((delivery) => (
            <li
              key={delivery.id}
              data-walk-item="pine"
              className="max-h-[352px] w-[460px] flex-none list-none overflow-y-auto"
            >
              <ShipmentCardView delivery={delivery} />
            </li>
          ))}
        </CardGroup>
      )}
      {watches.length > 0 && (
        <CardGroup
          name="Watches"
          count={watches.length}
          keys={deliveries.length === 0 && savingsPill}
        >
          {problem && (
            <li className="w-[248px] flex-none list-none">
              <CardProblem>{problem}</CardProblem>
            </li>
          )}
          {watches.map((watch) => (
            <WatchRow
              key={watch.id}
              watch={watch}
              busy={pendingIds.includes(watch.id)}
              onToggle={(active) => void toggleWatch(watch.id, active)}
              onDelete={() => void deleteWatch(watch.id)}
            />
          ))}
        </CardGroup>
      )}
    </>
  );
}
