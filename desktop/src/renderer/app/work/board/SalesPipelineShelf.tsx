// Sales command center KPI bar, CRM Sequence Guard banner, and Pipeline Analytics Shelf.
import { useState, type KeyboardEvent } from "react";
import type {
  SalesCurrencyRollup,
  SalesDealMixSlice,
  SalesEnrichmentFunnel,
  SalesFunnelStage,
  SalesSequenceGuardWarning,
  SalesStageBucket,
  SalesSummary,
  SalesVelocityPoint,
} from "../../../../contract/generated";
import {
  DonutChart,
  FunnelChart,
  type DonutSegment,
  type DonutTone,
  type FunnelStage,
  type FunnelTone,
} from "../../../components/charts";
import { cn } from "../../../lib/utils";
import { fmtAmount } from "../../rolodex";

const BUCKET_LABEL: Record<SalesStageBucket, string> = {
  leads: "Leads",
  qualified: "Qualified",
  proposal: "Proposal",
  closing: "Closing",
};

const BUCKET_TONE: Record<SalesStageBucket, FunnelTone> = {
  leads: "ink",
  qualified: "grow",
  proposal: "grow",
  closing: "grow",
};

const DONUT_TONES: readonly DonutTone[] = ["grow", "ink", "save", "muted"];

function formatPercent(pct: number): string {
  if (!Number.isFinite(pct)) return "0%";
  const rounded = Math.round(pct * 10) / 10;
  return `${Number.isInteger(rounded) ? rounded.toFixed(0) : rounded.toFixed(1)}%`;
}

function formatVelocityBadge(pct: number): string {
  const rounded = Math.round(pct);
  if (rounded > 0) return `+${rounded}%`;
  return `${rounded}%`;
}

function orderCurrencies(
  currencies: readonly SalesCurrencyRollup[],
  primaryCurrency: string | null | undefined,
): SalesCurrencyRollup[] {
  if (!primaryCurrency) return [...currencies];
  const primaryCode = primaryCurrency.trim().toUpperCase();
  return [...currencies].sort((a, b) => {
    const aIsPrimary = a.currency.trim().toUpperCase() === primaryCode;
    const bIsPrimary = b.currency.trim().toUpperCase() === primaryCode;
    if (aIsPrimary === bIsPrimary) return 0;
    return aIsPrimary ? -1 : 1;
  });
}

function formatWarningLine(warning: SalesSequenceGuardWarning): string {
  const countWord = warning.prospect_count === 1 ? "prospect" : "prospects";
  const verb = warning.prospect_count === 1 ? "overlaps" : "overlap";
  const names = (warning.sample_names ?? []).filter(Boolean).slice(0, 3);
  const sampleSuffix = names.length > 0 ? ` (${names.join(", ")})` : "";
  return `${warning.prospect_count} ${countWord} at ${warning.company} ${verb} an active ${warning.deal_stage} deal.${sampleSuffix}`;
}

/** Quiet single-line Sales KPI summary showing per-currency totals without mixing currencies. */
export function SalesKpiLine({ summary }: { summary: SalesSummary | null }) {
  if (!summary) return null;

  const openCurrencies = orderCurrencies(
    (summary.currencies ?? []).filter((c) => c.open_deal_count > 0),
    summary.primary_currency,
  );
  const activeCampaigns = summary.active_campaigns ?? 0;
  const repliesBooked = summary.replies_booked ?? 0;

  if (openCurrencies.length === 0 && activeCampaigns <= 0 && repliesBooked <= 0) {
    return null;
  }

  const closingCurrencies = openCurrencies.filter((c) => c.closing_deal_count > 0);
  const totalClosingCount = closingCurrencies.reduce((sum, c) => sum + c.closing_deal_count, 0);

  const segments: Array<{ key: string; node: React.ReactNode }> = [];

  if (openCurrencies.length > 0) {
    segments.push({
      key: "in-play",
      node: (
        <span className="inline-flex flex-wrap items-baseline gap-1.5">
          {openCurrencies.map((rollup, index) => (
            <span key={rollup.currency} className="inline-flex items-baseline gap-1.5">
              {index > 0 && (
                <span aria-hidden="true" className="text-ink-3">
                  ·
                </span>
              )}
              <span
                data-sales-kpi-currency={rollup.currency}
                className="font-semibold text-ink tabular-nums"
              >
                {fmtAmount(rollup.in_play_amount, rollup.currency)}
              </span>
            </span>
          ))}
          <span className="text-ink-3">in play</span>
        </span>
      ),
    });
  }

  if (activeCampaigns > 0) {
    segments.push({
      key: "campaigns",
      node: (
        <span className="inline-flex items-baseline gap-1">
          <span className="font-medium text-ink tabular-nums">{activeCampaigns}</span>
          <span className="text-ink-3">
            {activeCampaigns === 1 ? "active campaign" : "active campaigns"}
          </span>
        </span>
      ),
    });
  }

  if (closingCurrencies.length > 0) {
    segments.push({
      key: "closing",
      node: (
        <span className="inline-flex flex-wrap items-baseline gap-1">
          <span className="font-medium text-ink tabular-nums">{totalClosingCount}</span>
          <span className="text-ink-3">closing</span>
          <span className="text-ink-3">(</span>
          {closingCurrencies.map((rollup, index) => (
            <span key={rollup.currency} className="inline-flex items-baseline gap-1">
              {index > 0 && (
                <span aria-hidden="true" className="text-ink-3">
                  ·
                </span>
              )}
              <span className="font-medium text-ink tabular-nums">
                {fmtAmount(rollup.closing_amount, rollup.currency)}
              </span>
            </span>
          ))}
          <span className="text-ink-3">)</span>
        </span>
      ),
    });
  }

  if (repliesBooked > 0) {
    segments.push({
      key: "replies",
      node: (
        <span className="inline-flex items-baseline gap-1">
          <span className="font-medium text-ink tabular-nums">{repliesBooked}</span>
          <span className="text-ink-3">
            {repliesBooked === 1 ? "reply booked" : "replies booked"}
          </span>
        </span>
      ),
    });
  }

  return (
    <div
      data-sales-kpi=""
      className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5 rounded-paper border border-hair-2 bg-paper-2 px-3.5 py-2 text-meta text-ink-2"
    >
      <span aria-hidden="true" className="inline-block size-[7px] flex-none rounded-full bg-grow" />
      {segments.map((segment, index) => (
        <span key={segment.key} className="inline-flex flex-wrap items-baseline gap-x-2.5">
          {index > 0 && (
            <span aria-hidden="true" className="text-ink-3">
              ·
            </span>
          )}
          {segment.node}
        </span>
      ))}
    </div>
  );
}

/** Calm Save/Ember notice banner when outbound prospects overlap an active open CRM deal. */
export function SalesSequenceGuardBanner({
  warnings,
}: {
  warnings: readonly SalesSequenceGuardWarning[];
}) {
  if (warnings.length === 0) return null;

  return (
    <div
      data-sales-sequence-guard=""
      role="status"
      className="flex items-start gap-2.5 rounded-paper border border-save-line bg-save-soft px-4 py-3 text-body text-ink"
    >
      <span
        aria-hidden="true"
        className="mt-2 inline-block size-[7px] flex-none rounded-full bg-save"
      />
      {warnings.length === 1 && warnings[0] ? (
        <p className="m-0 text-body text-ink">
          <span className="font-medium text-ink">CRM Sequence Guard:</span>{" "}
          <span className="text-ink-2">{formatWarningLine(warnings[0])}</span>
        </p>
      ) : (
        <div className="min-w-0 flex-1">
          <p className="m-0 text-body font-medium text-ink">
            CRM Sequence Guard ({warnings.length} overlaps)
          </p>
          <ul className="mt-1 mb-0 flex list-none flex-col gap-0.5 p-0 text-meta text-ink-2">
            {warnings.map((warning) => (
              <li key={`${warning.deal_key}:${warning.company}`}>{formatWarningLine(warning)}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function PipelineFunnelCard({
  stages,
  primaryCurrency,
}: {
  stages: readonly SalesFunnelStage[];
  primaryCurrency: string | null | undefined;
}) {
  const totalDeals = stages.reduce((sum, stage) => sum + stage.count, 0);
  const maxCount = Math.max(0, ...stages.map((s) => s.count));

  const chartStages: FunnelStage[] = stages.map((stage) => {
    const bucketName = stage.label.trim() || BUCKET_LABEL[stage.id];
    const currency = stage.currency ?? primaryCurrency;
    const value =
      stage.amount > 0
        ? fmtAmount(stage.amount, currency)
        : `${stage.count} ${stage.count === 1 ? "deal" : "deals"}`;
    const ratio =
      stage.share_pct > 0 ? stage.share_pct / 100 : maxCount > 0 ? stage.count / maxCount : 0;

    return {
      label: `${bucketName} (${stage.count})`,
      value,
      share: `${Math.round(stage.share_pct)}%`,
      ratio,
      tone: BUCKET_TONE[stage.id],
    };
  });

  const mappedSources = stages
    .map((stage) => {
      const sources = (stage.source_stages ?? []).filter(Boolean);
      if (sources.length === 0) return null;
      const bucketName = stage.label.trim() || BUCKET_LABEL[stage.id];
      return { id: stage.id, bucketName, sources };
    })
    .filter((entry): entry is NonNullable<typeof entry> => entry !== null);

  return (
    <div
      data-sales-funnel=""
      className="flex flex-col rounded-sheet bg-paper-2 shadow-(--shadow-card)"
    >
      <FunnelChart
        title="Pipeline funnel"
        meta={`${totalDeals} open ${totalDeals === 1 ? "deal" : "deals"}`}
        stages={chartStages}
        className="flex-1 rounded-none bg-transparent shadow-none"
      />
      {mappedSources.length > 0 && (
        <div
          data-sales-funnel-sources=""
          className="flex flex-wrap items-center gap-x-2.5 gap-y-1 border-t border-hair-2 px-5 py-2.5 text-faint text-ink-3"
        >
          {mappedSources.map((entry, index) => (
            <span
              key={entry.id}
              title={`${entry.bucketName}: ${entry.sources.join(", ")}`}
              className="inline-flex items-baseline gap-1"
            >
              {index > 0 && <span aria-hidden="true">·</span>}
              <span className="font-medium text-ink-2">{entry.bucketName}:</span>
              <span>{entry.sources.join(", ")}</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function DealMixCard({
  slices,
  primaryCurrency,
}: {
  slices: readonly SalesDealMixSlice[];
  primaryCurrency: string | null | undefined;
}) {
  const mixCurrency = primaryCurrency ?? slices[0]?.currency ?? "USD";
  const normalizedCurrency = mixCurrency.trim().toUpperCase();
  const matchingSlices = slices.filter(
    (slice) => slice.currency.trim().toUpperCase() === normalizedCurrency,
  );
  const totalAmount = (matchingSlices.length > 0 ? matchingSlices : slices).reduce(
    (sum, slice) => sum + slice.amount,
    0,
  );
  const totalDeals = slices.reduce((sum, slice) => sum + slice.deal_count, 0);

  const segments: DonutSegment[] = slices.map((slice, index) => {
    const isOther = slice.key === "other" || slice.label.trim().toLowerCase() === "other";
    const tone: DonutTone = isOther ? "muted" : (DONUT_TONES[index % DONUT_TONES.length] ?? "ink");
    return {
      label: slice.label,
      value: fmtAmount(slice.amount, slice.currency),
      share: slice.share_pct > 1 ? slice.share_pct / 100 : slice.share_pct,
      tone,
    };
  });

  return (
    <DonutChart
      title="Deal mix"
      badge={`${totalDeals} ${totalDeals === 1 ? "deal" : "deals"}`}
      centerValue={fmtAmount(totalAmount, mixCurrency)}
      centerLabel="in play"
      segments={segments}
    />
  );
}

const VEL_W = 560;
const VEL_H = 172;
const VEL_PAD_L = 16;
const VEL_PAD_R = 16;
const VEL_PAD_T = 18;
const VEL_PAD_B = 26;
const VEL_PLOT_W = VEL_W - VEL_PAD_L - VEL_PAD_R;
const VEL_PLOT_H = VEL_H - VEL_PAD_T - VEL_PAD_B;
const VEL_GRID_ROWS = [0, 0.33, 0.66, 1] as const;

interface VelocityCoord {
  readonly x: number;
  readonly y: number;
  readonly point: SalesVelocityPoint;
}

function buildVelocityCoords(points: readonly SalesVelocityPoint[]): VelocityCoord[] {
  const values = points.map((p) => p.total_amount);
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const span = rawMax - rawMin;
  const pad = span > 0 ? span * 0.14 : Math.max(Math.abs(rawMax) * 0.15, 1);
  const minVal = Math.max(0, rawMin - pad);
  const maxVal = rawMax + pad;
  const range = maxVal - minVal || 1;

  return points.map((point, index) => ({
    x:
      points.length === 1
        ? VEL_PAD_L + VEL_PLOT_W / 2
        : VEL_PAD_L + (index / (points.length - 1)) * VEL_PLOT_W,
    y: VEL_PAD_T + (1 - (point.total_amount - minVal) / range) * VEL_PLOT_H,
    point,
  }));
}

function velocityAreaPolygon(coords: readonly VelocityCoord[]): string {
  if (coords.length < 2) return "";
  const baselineY = (VEL_PAD_T + VEL_PLOT_H).toFixed(1);
  const first = coords[0];
  const last = coords[coords.length - 1];
  if (!first || !last) return "";
  const line = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`);
  return [`${first.x.toFixed(1)},${baselineY}`, ...line, `${last.x.toFixed(1)},${baselineY}`].join(
    " ",
  );
}

function VelocityChartCard({
  points,
  velocityPct,
  currency,
  className,
}: {
  points: readonly SalesVelocityPoint[];
  velocityPct: number | null | undefined;
  currency: string | null | undefined;
  className?: string;
}) {
  const [selected, setSelected] = useState(() => Math.max(0, points.length - 1));
  const activeIndex = Math.min(Math.max(0, selected), points.length - 1);
  const coords = buildVelocityCoords(points);
  const activeCoord = coords[activeIndex];
  const activePoint = activeCoord?.point;
  const stepWidth = coords.length > 1 ? VEL_PLOT_W / (coords.length - 1) : VEL_PLOT_W;

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault();
      setSelected(Math.max(0, activeIndex - 1));
    } else if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault();
      setSelected(Math.min(points.length - 1, activeIndex + 1));
    } else if (event.key === "Home") {
      event.preventDefault();
      setSelected(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setSelected(points.length - 1);
    }
  };

  if (!activePoint || !activeCoord) return null;

  const hasPct = velocityPct !== null && velocityPct !== undefined && Number.isFinite(velocityPct);
  const activeAmountText = fmtAmount(activePoint.total_amount, currency);

  return (
    <section
      aria-label="Weekly pipeline velocity"
      data-sales-velocity=""
      className={cn("rounded-sheet bg-paper-2 p-5 shadow-(--shadow-card)", className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span aria-hidden="true" className="inline-block size-[7px] rounded-full bg-grow" />
          <h3 className="m-0 text-title font-medium text-ink">Pipeline velocity</h3>
        </div>
        {hasPct && (
          <span
            data-sales-velocity-pct=""
            className={cn(
              "rounded-full px-2.5 py-0.5 text-faint font-medium text-ink tabular-nums",
              velocityPct >= 0 ? "bg-grow-soft" : "bg-save-soft",
            )}
          >
            {formatVelocityBadge(velocityPct)}
          </span>
        )}
      </div>

      <div
        role="status"
        aria-live="polite"
        data-sales-velocity-readout=""
        className="mt-3.5 flex flex-wrap items-center justify-between gap-3 rounded-paper bg-paper px-3.5 py-2.5 shadow-(--shadow-line)"
      >
        <span data-velocity-week="" className="text-body font-medium text-ink">
          {activePoint.label}
        </span>
        <div className="flex flex-wrap items-baseline gap-3">
          <span data-velocity-amount="" className="text-body font-semibold text-ink tabular-nums">
            {activeAmountText}
          </span>
          <span data-velocity-deals="" className="text-meta text-ink-3 tabular-nums">
            {activePoint.deal_count} {activePoint.deal_count === 1 ? "deal" : "deals"}
          </span>
          {activePoint.closing_count > 0 && (
            <span className="text-meta text-ink-3 tabular-nums">
              · {activePoint.closing_count} closing
            </span>
          )}
        </div>
      </div>

      <div className="mt-3">
        <svg
          viewBox={`0 0 ${VEL_W} ${VEL_H}`}
          role="img"
          aria-label="Weekly pipeline velocity chart"
          className="block h-40 w-full overflow-visible"
        >
          {VEL_GRID_ROWS.map((frac) => {
            const y = VEL_PAD_T + frac * VEL_PLOT_H;
            return (
              <line
                key={frac}
                x1={VEL_PAD_L}
                x2={VEL_W - VEL_PAD_R}
                y1={y}
                y2={y}
                stroke="var(--color-hair-2)"
                strokeWidth={1}
              />
            );
          })}

          <polygon
            data-velocity-area=""
            points={velocityAreaPolygon(coords)}
            fill="var(--color-grow-soft)"
          />

          <polyline
            data-velocity-line=""
            points={coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ")}
            fill="none"
            stroke="var(--color-grow)"
            strokeWidth={2.5}
            strokeLinecap="round"
            strokeLinejoin="round"
          />

          <line
            x1={activeCoord.x}
            x2={activeCoord.x}
            y1={VEL_PAD_T}
            y2={VEL_H - VEL_PAD_B}
            stroke="var(--color-hair)"
            strokeWidth={1}
          />
          <circle
            cx={activeCoord.x}
            cy={activeCoord.y}
            r={4.5}
            fill="var(--color-grow)"
            stroke="var(--color-paper-2)"
            strokeWidth={2}
          />

          {coords.map((coord, index) => {
            const hitX = Math.max(VEL_PAD_L, coord.x - stepWidth / 2);
            const hitRight = Math.min(VEL_W - VEL_PAD_R, coord.x + stepWidth / 2);
            const hitWidth = Math.max(12, hitRight - hitX);
            return (
              <g key={coord.point.week_key}>
                <rect
                  data-velocity-hit={index}
                  x={hitX}
                  y={VEL_PAD_T}
                  width={hitWidth}
                  height={VEL_PLOT_H}
                  fill="transparent"
                  className="cursor-pointer"
                  onPointerEnter={() => setSelected(index)}
                  onClick={() => setSelected(index)}
                />
                <text
                  x={coord.x}
                  y={VEL_H - 6}
                  textAnchor={
                    index === 0 ? "start" : index === coords.length - 1 ? "end" : "middle"
                  }
                  fill={index === activeIndex ? "var(--color-ink)" : "var(--color-ink-3)"}
                  fontSize={11}
                >
                  {coord.point.label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <div className="mt-2 flex items-center gap-3">
        <input
          type="range"
          min={0}
          max={points.length - 1}
          step={1}
          value={activeIndex}
          aria-label="Weekly pipeline velocity scrubber"
          aria-valuetext={`${activePoint.label}: ${activeAmountText}, ${activePoint.deal_count} deals`}
          onChange={(event) => setSelected(Number(event.currentTarget.value))}
          onKeyDown={handleKeyDown}
          className="h-1.5 w-full cursor-pointer accent-ink"
        />
      </div>
    </section>
  );
}

function EnrichmentStrip({
  enrichment,
  primaryCurrency,
}: {
  enrichment: SalesEnrichmentFunnel;
  primaryCurrency: string | null | undefined;
}) {
  const hasStaged = enrichment.staged_amount !== null && enrichment.staged_amount !== undefined;
  const stagedCurrency = enrichment.staged_currency ?? primaryCurrency;

  const steps: Array<{
    key: string;
    label: string;
    value: string;
    caption?: string;
    accent?: boolean;
  }> = [
    {
      key: "enriched",
      label: "Enriched",
      value: enrichment.enriched.toLocaleString("en-US"),
    },
    {
      key: "personalized",
      label: "Personalized",
      value: enrichment.personalized.toLocaleString("en-US"),
    },
    {
      key: "replied",
      label: "Replied",
      value: enrichment.replied.toLocaleString("en-US"),
      ...(enrichment.reply_rate_pct !== null && enrichment.reply_rate_pct !== undefined
        ? { caption: `${formatPercent(enrichment.reply_rate_pct)} reply rate` }
        : {}),
      accent: true,
    },
  ];

  if (hasStaged && enrichment.staged_amount !== null && enrichment.staged_amount !== undefined) {
    steps.push({
      key: "staged",
      label: "Staged value",
      value: fmtAmount(enrichment.staged_amount, stagedCurrency),
      accent: true,
    });
  }

  return (
    <section
      aria-label="Enrichment to pipeline"
      data-sales-enrichment=""
      className="rounded-sheet bg-paper-2 p-5 shadow-(--shadow-card) lg:col-span-2"
    >
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="m-0 text-title font-medium text-ink">Enrichment to pipeline</h3>
      </div>

      <ol
        className={cn(
          "mt-3.5 mb-0 grid list-none grid-cols-2 gap-3 p-0",
          steps.length === 4 ? "sm:grid-cols-4" : "sm:grid-cols-3",
        )}
      >
        {steps.map((step) => (
          <li
            key={step.key}
            data-enrichment-step={step.key}
            className="flex flex-col gap-1 rounded-paper border border-hair-2 bg-paper px-3.5 py-3"
          >
            <span className="flex items-center gap-1.5 text-faint text-ink-3">
              {step.accent && (
                <span aria-hidden="true" className="inline-block size-[7px] rounded-full bg-grow" />
              )}
              <span>{step.label}</span>
            </span>
            <span className="text-title font-semibold text-ink tabular-nums">{step.value}</span>
            {step.caption && (
              <span className="text-faint text-ink-3 tabular-nums">{step.caption}</span>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Responsive analytics shelf displaying only the Sales pipeline cards that have real data. */
export function SalesPipelineShelf({ summary }: { summary: SalesSummary | null }) {
  if (!summary) return null;

  const funnel = summary.funnel ?? [];
  const dealMix = summary.deal_mix ?? [];
  const velocity = summary.velocity ?? [];
  const enrichment = summary.enrichment ?? null;

  const hasFunnel = funnel.some((stage) => stage.count > 0);
  const hasDealMix = dealMix.length > 0;
  const hasVelocity = velocity.length >= 2;
  const hasEnrichment = enrichment !== null;

  if (!hasFunnel && !hasDealMix && !hasVelocity && !hasEnrichment) {
    return null;
  }

  const topCardCount = Number(hasFunnel) + Number(hasDealMix);

  return (
    <div data-sales-pipeline="" className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {hasFunnel && (
        <PipelineFunnelCard stages={funnel} primaryCurrency={summary.primary_currency} />
      )}
      {hasDealMix && <DealMixCard slices={dealMix} primaryCurrency={summary.primary_currency} />}
      {hasVelocity && (
        <VelocityChartCard
          points={velocity}
          velocityPct={summary.velocity_pct}
          currency={summary.primary_currency}
          {...(topCardCount === 2 ? { className: "lg:col-span-2" } : {})}
        />
      )}
      {hasEnrichment && (
        <EnrichmentStrip enrichment={enrichment} primaryCurrency={summary.primary_currency} />
      )}
    </div>
  );
}
