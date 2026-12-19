// Interactive portfolio snapshot card with proportional allocation bar and asset-class filters.
import { useState } from "react";
import type { PortfolioCard } from "../../../contract/generated";
import { CardFrame, CardHeading, CardSub } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Button, buttonVariants } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { said, useCardChatAction } from "./card-chat-action";
import { formatMinor } from "./InteractiveFinanceCard";

type AssetClass = "cash" | "equity" | "etf" | "crypto" | "treasury" | "other";

interface PortfolioHoldingItem {
  name: string;
  symbol?: string | null | undefined;
  source: string;
  asset_class?: AssetClass | undefined;
  value_minor: number;
  allocation_pct: number;
  change_pct?: number | null | undefined;
}

const ASSET_CLASS_ORDER: readonly AssetClass[] = [
  "cash",
  "equity",
  "etf",
  "crypto",
  "treasury",
  "other",
];

const ASSET_CLASS_LABELS: Record<AssetClass, string> = {
  cash: "Cash",
  equity: "Equities",
  etf: "ETFs",
  crypto: "Crypto",
  treasury: "Treasury",
  other: "Other",
};

const SEGMENT_TONES = [
  "bg-ink",
  "bg-ink-2",
  "bg-ink-3",
  "bg-ink-4",
  "bg-ink/60",
  "bg-ink-2/60",
] as const;

function segmentTone(index: number): string {
  return SEGMENT_TONES[index % SEGMENT_TONES.length] ?? "bg-ink";
}

function formatAllocationPct(value: number): string {
  if (!Number.isFinite(value)) return "0%";
  const rounded = Math.round(value * 10) / 10;
  return Number.isInteger(rounded) ? `${rounded}%` : `${rounded.toFixed(1)}%`;
}

function formatChangePct(value: number): string {
  const fixed = value.toFixed(1);
  return value > 0 ? `+${fixed}%` : `${fixed}%`;
}

/** Interactive portfolio card with asset-class filtering, allocation bar, and holdings list. */
export function InteractivePortfolioCard({ card }: { card: PortfolioCard }) {
  const primaryCurrency = card.currency ?? "USD";
  const holdings: readonly PortfolioHoldingItem[] = card.holdings ?? [];
  const sources = card.sources ?? [];

  const [prevCard, setPrevCard] = useState(card);
  const [selectedClass, setSelectedClass] = useState<"all" | AssetClass>("all");
  const { sendPrompt } = useCardChatAction();

  if (prevCard !== card) {
    setPrevCard(card);
    setSelectedClass("all");
  }

  const presentClasses = ASSET_CLASS_ORDER.filter((assetClass) =>
    holdings.some((holding) => (holding.asset_class ?? "other") === assetClass),
  );
  const filteredHoldings =
    selectedClass === "all"
      ? holdings
      : holdings.filter((holding) => (holding.asset_class ?? "other") === selectedClass);

  const filteredSubtotalMinor = filteredHoldings.reduce(
    (sum, holding) => sum + holding.value_minor,
    0,
  );
  const filteredAllocationTotal = filteredHoldings.reduce(
    (sum, holding) => sum + Math.max(0, holding.allocation_pct),
    0,
  );
  const sourcesText = sources.length > 0 ? sources.join(", ") : null;

  const analyzePortfolio = () => {
    const scopePart =
      selectedClass === "all"
        ? ""
        : ` focused on ${ASSET_CLASS_LABELS[selectedClass]} (${formatMinor(filteredSubtotalMinor, primaryCurrency)})`;
    const totalLabel = formatMinor(card.total_minor, primaryCurrency);
    sendPrompt(
      `Analyze ${card.title} (${totalLabel}${card.change_label ? `, ${card.change_label}` : ""})${scopePart}`,
      "Analyze portfolio",
    );
  };

  return (
    <CardFrame label={card.title} compact>
      <div className="flex min-w-0 flex-col gap-3">
        <div className="flex min-w-0 items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-2.5">
            <span
              aria-hidden="true"
              className="grid size-9 flex-none place-items-center rounded-[10px] border border-hair-2 bg-paper text-ink-2 select-none"
            >
              <Icon name="trend" size="s" />
            </span>
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="text-faint text-ink-3 select-none">Portfolio</span>
              <CardHeading>{card.title}</CardHeading>
              <CardSub>{said(card.as_of, sourcesText)}</CardSub>
            </div>
          </div>
          <div className="flex flex-none flex-col items-end gap-1">
            <span className="text-title font-medium text-ink tabular-nums select-text">
              {formatMinor(card.total_minor, primaryCurrency)}
            </span>
            {card.change_label && (
              <span className="rounded-full border border-hair bg-paper px-2 py-px text-faint font-medium text-ink-2 tabular-nums select-text">
                {card.change_label}
              </span>
            )}
          </div>
        </div>

        {presentClasses.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <div
              role="group"
              aria-label="Asset classes"
              className="flex flex-wrap gap-1.5 select-none"
            >
              <button
                type="button"
                data-raw="chip"
                aria-pressed={selectedClass === "all"}
                onClick={() => setSelectedClass("all")}
                className={cn(
                  "rounded-[10px] border px-2.5 py-1 text-faint font-medium transition-colors",
                  selectedClass === "all"
                    ? "border-ink bg-ink text-paper"
                    : "border-hair bg-paper text-ink hover:bg-paper-3",
                )}
              >
                All
              </button>
              {presentClasses.map((assetClass) => {
                const isSelected = selectedClass === assetClass;
                return (
                  <button
                    key={assetClass}
                    type="button"
                    data-raw="chip"
                    aria-pressed={isSelected}
                    onClick={() => setSelectedClass(assetClass)}
                    className={cn(
                      "rounded-[10px] border px-2.5 py-1 text-faint font-medium transition-colors",
                      isSelected
                        ? "border-ink bg-ink text-paper"
                        : "border-hair bg-paper text-ink hover:bg-paper-3",
                    )}
                  >
                    {ASSET_CLASS_LABELS[assetClass]}
                  </button>
                );
              })}
            </div>

            {selectedClass !== "all" && (
              <div className="flex items-baseline justify-between gap-2 rounded-[10px] border border-hair-2 bg-paper px-3 py-1.5 text-faint tabular-nums">
                <span className="text-ink-3 select-none">
                  {ASSET_CLASS_LABELS[selectedClass]} subtotal (
                  {formatAllocationPct(filteredAllocationTotal)})
                </span>
                <span className="font-medium text-ink select-text">
                  {formatMinor(filteredSubtotalMinor, primaryCurrency)}
                </span>
              </div>
            )}
          </div>
        )}

        {filteredHoldings.length > 0 && (
          <div
            role="group"
            aria-label="Portfolio allocation"
            className="flex h-2.5 w-full gap-px overflow-hidden rounded-full bg-paper-3 select-none"
          >
            {filteredHoldings.map((holding, index) => {
              const widthPct =
                filteredAllocationTotal > 0
                  ? (Math.max(0, holding.allocation_pct) / filteredAllocationTotal) * 100
                  : 100 / filteredHoldings.length;
              return (
                <div
                  key={`${holding.name}-${holding.source}-${index}`}
                  title={`${holding.name}: ${formatAllocationPct(holding.allocation_pct)}`}
                  className={cn(
                    "h-full first:rounded-l-full last:rounded-r-full",
                    segmentTone(index),
                  )}
                  style={{ width: `${widthPct}%` }}
                />
              );
            })}
          </div>
        )}

        {filteredHoldings.length > 0 && (
          <div
            role="list"
            aria-label="Portfolio holdings"
            className="flex flex-col divide-y divide-hair-2 rounded-[10px] border border-hair-2 bg-paper"
          >
            {filteredHoldings.map((holding, index) => {
              const assetLabel = ASSET_CLASS_LABELS[holding.asset_class ?? "other"];
              return (
                <div
                  key={`${holding.name}-${holding.source}-${index}`}
                  role="listitem"
                  className="flex min-w-0 items-center justify-between gap-3 px-3 py-2 select-text"
                >
                  <div className="flex min-w-0 items-start gap-2">
                    <span
                      aria-hidden="true"
                      className={cn(
                        "mt-1.5 inline-block size-2 flex-none rounded-full",
                        segmentTone(index),
                      )}
                    />
                    <div className="flex min-w-0 flex-col gap-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="truncate text-meta font-medium text-ink">
                          {holding.name}
                        </span>
                        {holding.symbol && (
                          <span className="rounded-[4px] border border-hair-2 bg-paper-2 px-1.5 py-px font-mono text-faint text-ink-3">
                            {holding.symbol}
                          </span>
                        )}
                      </div>
                      <span className="truncate text-faint text-ink-3">
                        {said(holding.source, assetLabel)}
                      </span>
                    </div>
                  </div>
                  <div className="flex flex-none flex-col items-end gap-0.5 tabular-nums">
                    <span className="text-meta font-medium text-ink">
                      {formatMinor(holding.value_minor, primaryCurrency)}
                    </span>
                    <div className="flex items-center gap-1.5 text-faint">
                      <span className="text-ink-3">
                        {formatAllocationPct(holding.allocation_pct)}
                      </span>
                      {holding.change_pct != null && (
                        <span className="rounded-full border border-hair bg-paper-2 px-1.5 py-px font-medium text-ink-2">
                          {formatChangePct(holding.change_pct)}
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5 select-none">
          <Button type="button" variant="quiet" size="sm" onClick={analyzePortfolio}>
            Analyze portfolio
          </Button>
          {card.url && (
            <a
              href={card.url}
              target="_blank"
              rel="noreferrer"
              className={buttonVariants({ variant: "quiet", size: "sm" })}
            >
              Open
            </a>
          )}
        </div>
      </div>
    </CardFrame>
  );
}
