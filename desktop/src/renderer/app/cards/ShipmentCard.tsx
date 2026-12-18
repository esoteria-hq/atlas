// Shared 4-stage shipment tracker with folded scan history for chat cards and Routines.
import { useId, useState } from "react";
import type { DeliveryView, ShipmentCard, ShipmentStage } from "../../../contract/generated";
import { CardFrame, CardHeading, CardStatePill, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { buttonVariants } from "../../components/ui/button";
import { cn } from "../../lib/utils";

type ShipmentCardViewProps =
  { delivery: DeliveryView; card?: never } | { card: ShipmentCard; delivery?: never };

interface ShipmentDisplay {
  item: string;
  merchant: string;
  orderNumber: string;
  carrier: string;
  statusHeadline: string;
  arrivalText: string;
  trackingUrl: string;
  stage: ShipmentStage;
  latestScan: string;
  previousUpdates: readonly string[];
  supersededCount: number;
}

const TRACK_STAGES = [
  { key: "ordered", label: "Ordered" },
  { key: "shipped", label: "Shipped" },
  { key: "out_for_delivery", label: "Out for delivery" },
  { key: "delivered", label: "Delivered" },
] as const;

type StageLook = {
  label: string;
  completedCount: number;
  activeIndex: number | null;
  pillKind: "neutral" | "working" | "delivered" | "warn";
};

const STAGE_LOOK: Record<ShipmentStage, StageLook> = {
  ordered: { label: "Ordered", completedCount: 1, activeIndex: null, pillKind: "neutral" },
  shipped: { label: "Shipped", completedCount: 2, activeIndex: null, pillKind: "neutral" },
  out_for_delivery: {
    label: "Out for delivery",
    completedCount: 2,
    activeIndex: 2,
    pillKind: "working",
  },
  delivered: { label: "Delivered", completedCount: 4, activeIndex: null, pillKind: "delivered" },
  delayed: { label: "Delayed", completedCount: 1, activeIndex: null, pillKind: "warn" },
  cancelled: { label: "Cancelled", completedCount: 0, activeIndex: null, pillKind: "warn" },
};

function normalizeShipment(props: ShipmentCardViewProps): ShipmentDisplay {
  if (props.delivery) {
    const { delivery } = props;
    return {
      item: delivery.item_summary,
      merchant: delivery.merchant,
      orderNumber: delivery.order_number,
      carrier: delivery.carrier,
      statusHeadline: delivery.status_headline,
      arrivalText: delivery.arrival_text ?? "",
      trackingUrl: delivery.tracking_url,
      stage: delivery.stage,
      latestScan: delivery.latest_scan ?? "",
      previousUpdates: delivery.previous_updates ?? [],
      supersededCount: delivery.superseded_count ?? delivery.previous_updates?.length ?? 0,
    };
  }
  const { card } = props;
  const tracking = card.tracking ?? null;
  return {
    item: card.item,
    merchant: tracking?.merchant ?? "",
    orderNumber: tracking?.order_number ?? "",
    carrier: card.carrier,
    statusHeadline: card.status,
    arrivalText: card.arrival ?? "",
    trackingUrl: card.url,
    stage: tracking?.stage ?? "ordered",
    latestScan: tracking?.latest_scan ?? "",
    previousUpdates: tracking?.previous_updates ?? [],
    supersededCount: tracking?.superseded_count ?? tracking?.previous_updates?.length ?? 0,
  };
}

function formatArrival(arrivalText: string): string | null {
  const trimmed = arrivalText.trim();
  if (!trimmed) return null;
  if (/^(?:arrives|delivered|expected)\b/i.test(trimmed)) return trimmed;
  return `arrives ${trimmed}`;
}

function StagePill({ stage }: { stage: ShipmentStage }) {
  const look = STAGE_LOOK[stage];
  switch (look.pillKind) {
    case "working":
      return (
        <span data-working="" className="select-none">
          <CardStatePill state={{ tone: "working", word: look.label }} />
        </span>
      );
    case "warn":
      return (
        <span className="select-none">
          <CardStatePill state={{ tone: "failure", word: look.label }} />
        </span>
      );
    case "delivered":
      return (
        <span
          data-shipment-stage="delivered"
          className="inline-flex flex-none items-center gap-1 rounded-full bg-paper-2 px-2 py-0.5 text-faint font-medium whitespace-nowrap text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] select-none"
        >
          <Icon name="check" size="xs" />
          <span>{look.label}</span>
        </span>
      );
    case "neutral":
      return (
        <span
          data-shipment-stage={stage}
          className="inline-flex flex-none items-center gap-1 rounded-full bg-paper-2 px-2 py-0.5 text-faint font-medium whitespace-nowrap text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] select-none"
        >
          <span>{look.label}</span>
        </span>
      );
    default: {
      const _exhaustive: never = look.pillKind;
      return _exhaustive;
    }
  }
}

export function ShipmentCardView(props: ShipmentCardViewProps) {
  const [updatesOpen, setUpdatesOpen] = useState(false);
  const updatesId = useId();
  const data = normalizeShipment(props);
  const look = STAGE_LOOK[data.stage];
  const earlierCount = Math.max(data.supersededCount, data.previousUpdates.length);
  const arrival = formatArrival(data.arrivalText);
  const metaLine = [data.carrier, data.statusHeadline, arrival].filter(Boolean).join(" · ");
  const safeUrl = /^https?:\/\//i.test(data.trackingUrl) ? data.trackingUrl : "";
  const orderText = data.orderNumber
    ? data.orderNumber.startsWith("#")
      ? `Order ${data.orderNumber}`
      : `Order #${data.orderNumber}`
    : "";

  return (
    <CardFrame label={data.item} compact>
      <div className="flex flex-wrap items-center justify-between gap-2 select-none">
        <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-faint text-ink-3">
          <Icon name="layers" size="xs" className="flex-none text-ink-2" />
          <span className={cn("font-medium text-ink-2", data.merchant && "select-text")}>
            {data.merchant || "Shipment"}
          </span>
          {orderText && (
            <>
              <span aria-hidden="true">·</span>
              <span className="tabular-nums select-text">{orderText}</span>
            </>
          )}
        </div>
        <StagePill stage={data.stage} />
      </div>

      <div
        role="group"
        aria-label="Delivery progress"
        className="grid grid-cols-4 gap-1.5 select-none"
      >
        {TRACK_STAGES.map((step, index) => {
          const completed = index < look.completedCount;
          const active = look.activeIndex === index;
          return (
            <div
              key={step.key}
              data-stage-step={step.key}
              data-stage-state={active ? "active" : completed ? "completed" : "pending"}
              data-working={active ? "" : undefined}
              className="flex min-w-0 flex-col gap-1"
            >
              <span
                aria-hidden="true"
                className={cn(
                  "block h-1.5 w-full rounded-full",
                  active ? "bg-work" : completed ? "bg-ink" : "bg-paper-3",
                )}
              />
              <span
                className={cn(
                  "truncate text-faint",
                  active || completed ? "font-medium text-ink" : "text-ink-3",
                )}
              >
                {step.label}
              </span>
            </div>
          );
        })}
      </div>

      <div className="flex min-w-0 flex-col gap-0.5">
        <CardHeading>{data.item}</CardHeading>
        {metaLine && <CardSub>{metaLine}</CardSub>}
        {data.latestScan && (
          <p className="m-0 text-meta text-ink-2 select-text [overflow-wrap:anywhere]">
            {data.latestScan}
          </p>
        )}
      </div>

      {(earlierCount > 0 || safeUrl) && (
        <div className="flex flex-wrap items-center gap-2 pt-0.5 select-none">
          {earlierCount > 0 && (
            <button
              type="button"
              aria-expanded={updatesOpen}
              aria-controls={updatesId}
              onClick={() => setUpdatesOpen(!updatesOpen)}
              className="inline-flex items-center gap-1 text-faint font-medium text-ink-3 hover:text-ink"
            >
              <span>
                {earlierCount === 1
                  ? "Updated · 1 earlier scan"
                  : `Updated · ${earlierCount} earlier scans`}
              </span>
              <Icon
                name="down"
                size="xs"
                className={cn(
                  "transition-transform motion-reduce:transition-none",
                  updatesOpen && "rotate-180",
                )}
              />
            </button>
          )}
          {safeUrl && (
            <a
              href={safeUrl}
              target="_blank"
              rel="noreferrer"
              className={buttonVariants({
                variant: "quiet",
                size: "sm",
                className: "ml-auto flex-none",
              })}
            >
              Track package
            </a>
          )}
        </div>
      )}

      {updatesOpen && earlierCount > 0 && (
        <div id={updatesId} className="rounded-inset bg-paper px-3 py-2 text-faint text-ink-2">
          {data.previousUpdates.length > 0 ? (
            <ul
              aria-label="Earlier scans"
              className="m-0 flex list-none flex-col gap-1 p-0 select-text"
            >
              {data.previousUpdates.map((entry, idx) => (
                <li key={`${idx}-${entry}`} className="[overflow-wrap:anywhere]">
                  {entry}
                </li>
              ))}
            </ul>
          ) : (
            <span className="select-none">
              {earlierCount === 1
                ? "1 earlier scan folded"
                : `${earlierCount} earlier scans folded`}
            </span>
          )}
        </div>
      )}
    </CardFrame>
  );
}
