// Interactive portfolio snapshot card with proportional allocation bar and asset-class filters.
import { useState } from "react";
import type { PortfolioCard } from "../../../contract/generated";
import { CardFrame } from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { said, useCardChatAction } from "./card-chat-action";
import { FoundFoot, FoundHead, partOf, PickChip } from "./found-card";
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
  /** The holding under the hand, in the bar or in the list: both show it. */
  const [over, setOver] = useState<number | null>(null);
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
      <FoundHead
        icon="trend"
        kind="Portfolio"
        title={card.title}
        sub={said(card.as_of, sourcesText)}
        figure={formatMinor(card.total_minor, primaryCurrency)}
        under={card.change_label}
      />
      <div data-light="pine" className="flex min-w-0 flex-col gap-3">
        {presentClasses.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <div
              role="group"
              aria-label="Asset classes"
              className="flex flex-wrap gap-1.5 select-none"
            >
              <PickChip picked={selectedClass === "all"} onClick={() => setSelectedClass("all")}>
                All
              </PickChip>
              {presentClasses.map((assetClass) => (
                <PickChip
                  key={assetClass}
                  picked={selectedClass === assetClass}
                  onClick={() => setSelectedClass(assetClass)}
                >
                  {ASSET_CLASS_LABELS[assetClass]}
                </PickChip>
              ))}
            </div>

            {selectedClass !== "all" && (
              <div className="flex items-baseline justify-between gap-2 pt-1 text-faint">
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
            className="flex h-4 w-full gap-0.5 select-none"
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
                  onPointerEnter={() => setOver(index)}
                  onPointerLeave={() => setOver(null)}
                  className={cn(
                    "h-full transition-opacity duration-150 first:rounded-l-[4px] last:rounded-r-[4px]",
                    over !== null && over !== index && "opacity-35",
                  )}
                  style={{ ...partOf(index), width: `${widthPct}%` }}
                />
              );
            })}
          </div>
        )}

        {filteredHoldings.length > 0 && (
          <div role="list" aria-label="Portfolio holdings" className="-mx-2 flex flex-col">
            {filteredHoldings.map((holding, index) => {
              const assetLabel = ASSET_CLASS_LABELS[holding.asset_class ?? "other"];
              return (
                <div
                  key={`${holding.name}-${holding.source}-${index}`}
                  role="listitem"
                  onPointerEnter={() => setOver(index)}
                  onPointerLeave={() => setOver(null)}
                  className={cn(
                    "flex min-w-0 items-center justify-between gap-3 rounded-[6px] px-2 py-1.5 transition-colors select-text",
                    over === index && "bg-paper",
                  )}
                >
                  <div className="flex min-w-0 items-start gap-2">
                    <span
                      aria-hidden="true"
                      className="mt-1.5 inline-block size-2 flex-none rounded-[4px]"
                      style={partOf(index)}
                    />
                    <div className="flex min-w-0 flex-col gap-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="truncate text-meta font-medium text-ink">
                          {holding.name}
                        </span>
                        {holding.symbol && (
                          <span className="text-faint text-ink-3">{holding.symbol}</span>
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
                        <span className="font-medium text-ink-2">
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

        <FoundFoot url={card.url}>
          <Button type="button" variant="quiet" size="sm" onClick={analyzePortfolio}>
            Analyze portfolio
          </Button>
        </FoundFoot>
      </div>
    </CardFrame>
  );
}
