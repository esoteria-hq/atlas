// Routines commerce section: active deliveries, price/restock/reorder watches, and monthly
// savings.
import type { CommerceWatchKind, WatchView } from "../../../contract/generated";
import { BookMark } from "../../components/book-mark";
import { CardProblem } from "../../components/card-frame";
import { Section } from "../../components/page";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { cn } from "../../lib/utils";
import { useCommerceTracking } from "../../store/commerce";
import { ShipmentCardView } from "../cards/ShipmentCard";

const WATCH_KIND_LABELS: Record<CommerceWatchKind, string> = {
  price_drop: "Price drop",
  restock: "Restock",
  buy_then: "Buy then",
  subscription_trial: "Trial watch",
};

function formatRenewDate(epochSeconds: number): string {
  return new Date(epochSeconds * 1000).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

function savePillLabel(display: string | undefined): string {
  const trimmed = (display ?? "").trim();
  if (!trimmed) return "Save";
  return /^save\b/i.test(trimmed) ? trimmed : `Save ${trimmed}`;
}

function WatchStatusPill({ status }: { status: WatchView["status"] }) {
  switch (status) {
    case "paused_over_ceiling":
      return (
        <span className="inline-flex flex-none items-center rounded-full bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2">
          Paused · over ceiling
        </span>
      );
    case "paused":
      return (
        <span className="inline-flex flex-none items-center rounded-full bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2">
          Paused
        </span>
      );
    case "expired":
      return (
        <span className="inline-flex flex-none items-center rounded-full bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2">
          Expired
        </span>
      );
    case "triggered":
    case "completed":
      return (
        <span className="inline-flex flex-none items-center rounded-full bg-paper-2 px-2 py-0.5 text-faint font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]">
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
      className="flex items-center gap-3.5 border-t border-hair-2 px-sheet py-4 first:border-t-0"
    >
      <Switch
        on={active}
        disabled={busy || immutable}
        onFlip={() => onToggle(!active)}
        label={watch.title}
      />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className={cn("text-row font-medium text-ink", !active && "text-ink-3")}>
            {watch.title}
          </span>
          <span className="inline-flex flex-none items-center rounded-full bg-paper px-2 py-0.5 text-faint text-ink-2">
            {WATCH_KIND_LABELS[watch.kind]}
          </span>
          <WatchStatusPill status={watch.status} />
          {(watch.savings_minor ?? 0) > 0 && (
            <span className="inline-flex flex-none items-center gap-1.5 rounded-full bg-save-soft px-2 py-0.5 text-faint font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-save-line)] tabular-nums">
              <BookMark book="save" />
              <span>{savePillLabel(watch.savings_display)}</span>
            </span>
          )}
        </div>
        {details && <span className="text-meta text-ink-3">{details}</span>}
        {watch.last_note && <span className="text-body text-ink-2">{watch.last_note}</span>}
      </div>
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
      <span className="inline-flex items-center gap-1.5 rounded-full bg-save-soft px-2.5 py-0.5 text-faint font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-save-line)] tabular-nums">
        <BookMark book="save" />
        <span>Saved {monthlySavingsDisplay} this month</span>
      </span>
    ) : null;

  return (
    <>
      {deliveries.length > 0 && (
        <Section
          label="Active deliveries"
          right={
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-meta text-ink-3 tabular-nums">{deliveries.length}</span>
              {savingsPill}
            </div>
          }
        >
          <div className="flex flex-col gap-3">
            {deliveries.map((delivery) => (
              <ShipmentCardView key={delivery.id} delivery={delivery} />
            ))}
          </div>
        </Section>
      )}

      {watches.length > 0 && (
        <Section
          label="Price, restock & reorder watches"
          right={
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-meta text-ink-3 tabular-nums">{watches.length}</span>
              {deliveries.length === 0 && savingsPill}
            </div>
          }
        >
          {problem && <CardProblem>{problem}</CardProblem>}
          <ul className="m-0 list-none rounded-sheet bg-paper-2 p-0 shadow-(--shadow-card)">
            {watches.map((watch) => (
              <WatchRow
                key={watch.id}
                watch={watch}
                busy={pendingIds.includes(watch.id)}
                onToggle={(active) => void toggleWatch(watch.id, active)}
                onDelete={() => void deleteWatch(watch.id)}
              />
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}
