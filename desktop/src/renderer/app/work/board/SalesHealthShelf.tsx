// Sales outreach health shelf: deliverability and domain health radial gauge alongside a 7-day
// rolling reply-rate trajectory chart for active campaigns.
import { useId } from "react";
import type {
  DnsCheckState,
  SalesCampaignsHealth,
  SalesCampaignTrajectory,
  SalesDeliverability,
} from "../../../../contract/generated";
import { SectionLabel } from "../../../components/page";
import { cn } from "../../../lib/utils";

const GAUGE_SIZE = 88;
const GAUGE_CENTER = GAUGE_SIZE / 2;
const GAUGE_RADIUS = 36;
const GAUGE_STROKE = 6;
const GAUGE_CIRCUMFERENCE = 2 * Math.PI * GAUGE_RADIUS;
const HEALTHY_THRESHOLD = 95;

const CHART_W = 320;
const CHART_H = 128;
const PAD_L = 34;
const PAD_R = 10;
const PAD_T = 10;
const PAD_B = 22;
const PLOT_W = CHART_W - PAD_L - PAD_R;
const PLOT_H = CHART_H - PAD_T - PAD_B;
const FALLBACK_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

const SERIES_COLORS = [
  { stroke: "var(--color-grow)", swatch: "bg-grow" },
  { stroke: "var(--color-ink)", swatch: "bg-ink" },
  { stroke: "var(--color-save)", swatch: "bg-save" },
  { stroke: "var(--color-ink-3)", swatch: "bg-ink-3" },
] as const;

const DNS_STATE: Record<DnsCheckState, { label: string; dot: string; pill: string }> = {
  pass: {
    label: "Pass",
    dot: "bg-grow",
    pill: "border-grow-line bg-grow-soft text-ink",
  },
  missing: {
    label: "Missing",
    dot: "bg-save",
    pill: "border-save-line bg-save-soft text-ink",
  },
  not_checked: {
    label: "Not checked",
    dot: "bg-ink-4",
    pill: "border-hair-2 bg-paper-3 text-ink-3",
  },
};

function formatPct(value: number): string {
  const rounded = Math.round(value * 10) / 10;
  return Number.isInteger(rounded) ? `${rounded}` : `${rounded}`;
}

function DeliverabilityCard({ deliverability }: { deliverability: SalesDeliverability }) {
  const totalSent = deliverability.total_sent ?? 0;
  const inboxes = deliverability.inboxes ?? [];
  const blockedBounces = deliverability.blocked_bounces ?? 0;
  const bounceRate = deliverability.bounce_rate_pct ?? null;
  const score = totalSent > 0 ? (deliverability.health_score_pct ?? null) : null;
  const clamped = score === null ? 0 : Math.min(100, Math.max(0, score));
  const isHealthy = score !== null && clamped >= HEALTHY_THRESHOLD;
  const dashOffset = GAUGE_CIRCUMFERENCE * (1 - clamped / 100);
  const statusLabel = score === null ? "No sends yet" : isHealthy ? "Healthy" : "Watch";
  const dnsRecords: readonly {
    key: "spf" | "dkim" | "dmarc";
    label: string;
    state: DnsCheckState;
  }[] = [
    { key: "spf", label: "SPF", state: deliverability.spf },
    { key: "dkim", label: "DKIM", state: deliverability.dkim },
    { key: "dmarc", label: "DMARC", state: deliverability.dmarc },
  ];

  return (
    <div
      data-sales-deliverability=""
      className="flex min-w-0 flex-col justify-between gap-4 rounded-paper border border-hair-2 bg-paper-2 p-4 shadow-(--shadow-card)"
    >
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="m-0 text-meta font-medium text-ink">Deliverability &amp; domain health</h3>
        {deliverability.domain && (
          <span data-deliverability-domain="" className="truncate font-mono text-faint text-ink-3">
            {deliverability.domain}
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-5">
        <div
          data-deliverability-gauge=""
          className="relative flex size-[88px] flex-none items-center justify-center"
        >
          <svg
            width={GAUGE_SIZE}
            height={GAUGE_SIZE}
            viewBox={`0 0 ${GAUGE_SIZE} ${GAUGE_SIZE}`}
            aria-hidden="true"
            className="block"
          >
            <circle
              cx={GAUGE_CENTER}
              cy={GAUGE_CENTER}
              r={GAUGE_RADIUS}
              fill="none"
              stroke="var(--color-paper-3)"
              strokeWidth={GAUGE_STROKE}
            />
            {score !== null && (
              <circle
                data-deliverability-arc=""
                cx={GAUGE_CENTER}
                cy={GAUGE_CENTER}
                r={GAUGE_RADIUS}
                fill="none"
                stroke={isHealthy ? "var(--color-grow)" : "var(--color-save)"}
                strokeWidth={GAUGE_STROKE}
                strokeLinecap="round"
                strokeDasharray={GAUGE_CIRCUMFERENCE}
                strokeDashoffset={dashOffset}
                transform={`rotate(-90 ${GAUGE_CENTER} ${GAUGE_CENTER})`}
              />
            )}
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
            <span
              data-deliverability-score=""
              className="text-title leading-none font-medium text-ink tabular-nums"
            >
              {score !== null ? `${formatPct(score)}%` : "--"}
            </span>
            <span className="mt-1 text-label leading-none text-ink-3">{statusLabel}</span>
          </div>
        </div>

        <dl className="m-0 grid min-w-0 flex-1 grid-cols-1 gap-1.5 text-faint">
          <div className="flex items-baseline justify-between gap-2">
            <dt className="text-ink-3">Sending inboxes</dt>
            <dd
              data-deliverability-inboxes={inboxes.length}
              className="m-0 font-medium text-ink tabular-nums"
            >
              {inboxes.length} active {inboxes.length === 1 ? "inbox" : "inboxes"}
            </dd>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <dt className="text-ink-3">Bounce rate</dt>
            <dd
              data-deliverability-bounce-rate=""
              className="m-0 font-medium text-ink tabular-nums"
            >
              {bounceRate !== null ? `${formatPct(bounceRate)}%` : "--"}
            </dd>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <dt className="text-ink-3">Blocked bounces</dt>
            <dd
              data-deliverability-blocked-bounces=""
              className="m-0 font-medium text-ink tabular-nums"
            >
              {blockedBounces}
            </dd>
          </div>
        </dl>
      </div>

      <div className="flex flex-wrap items-center gap-1.5 border-t border-hair-2 pt-3">
        {dnsRecords.map((record) => {
          const style = DNS_STATE[record.state];
          return (
            <span
              key={record.key}
              data-dns-record={record.key}
              data-dns-state={record.state}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-label font-medium whitespace-nowrap",
                style.pill,
              )}
            >
              <span aria-hidden="true" className={cn("size-1.5 rounded-full", style.dot)} />
              <span>
                {record.label} · {style.label}
              </span>
            </span>
          );
        })}
      </div>
    </div>
  );
}

function TrajectoryCard({ trajectory }: { trajectory: readonly SalesCampaignTrajectory[] }) {
  const series = trajectory.slice(0, 4);
  const rawMax = Math.max(0, ...series.flatMap((s) => (s.days ?? []).map((d) => d.reply_rate_pct)));
  const yMax = Math.min(100, Math.max(10, Math.ceil(rawMax / 5) * 5));
  const yTicks = [yMax, Math.round(yMax / 2), 0];
  const dayLabels = series.find((s) => (s.days ?? []).length > 0)?.days?.map((d) => d.label) ?? [
    ...FALLBACK_DAYS,
  ];
  const labelCount = Math.max(1, dayLabels.length);

  const xOf = (index: number, count: number) =>
    count <= 1 ? PAD_L + PLOT_W / 2 : PAD_L + (index / (count - 1)) * PLOT_W;
  const yOf = (rate: number) =>
    PAD_T + PLOT_H - (Math.min(yMax, Math.max(0, rate)) / yMax) * PLOT_H;

  return (
    <div
      data-sales-trajectory=""
      className="flex min-w-0 flex-col justify-between gap-3 rounded-paper border border-hair-2 bg-paper-2 p-4 shadow-(--shadow-card)"
    >
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="m-0 text-meta font-medium text-ink">7-day rolling reply trajectory</h3>
        <span className="text-faint text-ink-3">Reply rate %</span>
      </div>

      <svg
        role="img"
        aria-label="7-day rolling reply rate trajectory"
        viewBox={`0 0 ${CHART_W} ${CHART_H}`}
        className="h-32 w-full overflow-visible"
      >
        {yTicks.map((tick) => {
          const y = yOf(tick);
          return (
            <g key={tick}>
              <line
                x1={PAD_L}
                y1={y}
                x2={CHART_W - PAD_R}
                y2={y}
                stroke="var(--color-hair-2)"
                strokeWidth="1"
              />
              <text
                x={PAD_L - 6}
                y={y + 3}
                textAnchor="end"
                fill="var(--color-ink-3)"
                fontSize="10"
                className="tabular-nums"
              >
                {tick}%
              </text>
            </g>
          );
        })}

        {dayLabels.map((label, idx) => (
          <text
            key={`${label}-${idx}`}
            x={xOf(idx, labelCount)}
            y={CHART_H - 4}
            textAnchor="middle"
            fill="var(--color-ink-3)"
            fontSize="10"
          >
            {label}
          </text>
        ))}

        {series.map((item, idx) => {
          const days = item.days ?? [];
          if (days.length === 0) return null;
          const color = SERIES_COLORS[idx] ?? SERIES_COLORS[3];
          const points = days.map((d, i) => ({
            x: xOf(i, days.length),
            y: yOf(d.reply_rate_pct),
          }));
          const path = points
            .map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
            .join(" ");
          const last = points.at(-1);
          return (
            <g key={item.campaign_id} data-trajectory-series={item.campaign_id}>
              <path
                d={path}
                fill="none"
                stroke={color.stroke}
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              {last && <circle cx={last.x} cy={last.y} r="2.75" fill={color.stroke} />}
            </g>
          );
        })}
      </svg>

      <ul className="m-0 flex list-none flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-hair-2 p-0 pt-3">
        {series.map((item, idx) => {
          const color = SERIES_COLORS[idx] ?? SERIES_COLORS[3];
          const latest = item.days?.at(-1)?.reply_rate_pct ?? 0;
          return (
            <li
              key={item.campaign_id}
              data-trajectory-legend={item.campaign_id}
              className="flex min-w-0 items-center gap-1.5 text-faint"
            >
              <span
                aria-hidden="true"
                className={cn("size-2 flex-none rounded-full", color.swatch)}
              />
              <span className="max-w-[140px] truncate text-ink-2">{item.name}</span>
              <span className="font-medium text-ink tabular-nums">{formatPct(latest)}%</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function SalesHealthShelf({ health }: { health: SalesCampaignsHealth | null }) {
  const heading = useId();
  if (!health) return null;
  const trajectory = health.trajectory ?? [];
  const { deliverability } = health;
  const totalSent = deliverability.total_sent ?? 0;
  const inboxes = deliverability.inboxes ?? [];
  if (trajectory.length === 0 && totalSent === 0 && inboxes.length === 0) return null;
  const hasTrajectory = trajectory.length > 0;

  return (
    <section data-sales-health="" aria-labelledby={heading} className="flex flex-col gap-3">
      <SectionLabel id={heading}>Campaign health</SectionLabel>
      <div className={cn("grid grid-cols-1 gap-4", hasTrajectory && "lg:grid-cols-2")}>
        <DeliverabilityCard deliverability={deliverability} />
        {hasTrajectory && <TrajectoryCard trajectory={trajectory} />}
      </div>
    </section>
  );
}
