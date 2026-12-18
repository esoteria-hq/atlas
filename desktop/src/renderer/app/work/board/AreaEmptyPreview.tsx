// Calm day-one preview card for business Work areas showing what unlocks once tools connect.
// Uses muted schematic geometry only: never fake dollar figures, never data-roving or autoFocus.
import { Icon, type IconName } from "../../../components/icon";
import { Button } from "../../../components/ui/button";
import { cn } from "../../../lib/utils";
import type { Area } from "../areas";

type BusinessAreaId = "sales" | "marketing" | "finance" | "operations";

export interface AreaEmptyPreviewProps {
  area: Pick<Area, "id" | "label">;
  onConnect?: () => void;
  className?: string;
}

interface PreviewCopy {
  readonly icon: IconName;
  readonly heading: string;
  readonly body: string;
  readonly items: readonly string[];
  readonly connectLabel: string;
}

const PREVIEW_COPY: Readonly<Record<BusinessAreaId, PreviewCopy>> = {
  sales: {
    icon: "sales",
    heading: "Pipeline and outreach appear here",
    body: "Connect your CRM or mailbox so Atlas can track deal stages, buyer follow-ups, and outreach reply rates.",
    items: ["Stage funnel", "Active deals", "Buyer follow-ups"],
    connectLabel: "Connect sales tools",
  },
  marketing: {
    icon: "marketing",
    heading: "Channel mix and reads appear here",
    body: "Connect your analytics or ad accounts so Atlas can track campaign mix, live spend, and competitor reads.",
    items: ["Channel share", "Live campaigns", "Competitor reads"],
    connectLabel: "Connect marketing tools",
  },
  finance: {
    icon: "finance",
    heading: "Cash runway and spend appear here",
    body: "Connect your bank or accounting tools so Atlas can map cash trajectory, invoices, and duplicate spend.",
    items: ["Cash runway", "Invoice status", "Spend overlaps"],
    connectLabel: "Connect finance tools",
  },
  operations: {
    icon: "ops",
    heading: "Open items and schedules appear here",
    body: "Connect your calendar, Slack, or task tools so Atlas can track open blockers, vendor checks, and routines.",
    items: ["Today's schedule", "Open blockers", "Recurring routines"],
    connectLabel: "Connect operations tools",
  },
};

function isBusinessArea(id: string): id is BusinessAreaId {
  return id === "sales" || id === "marketing" || id === "finance" || id === "operations";
}

function SalesSchematic() {
  const bars = [
    { label: "Prospects", width: "92%", tone: "bg-grow-soft" },
    { label: "Replied", width: "68%", tone: "bg-paper-3" },
    { label: "Active", width: "46%", tone: "bg-paper-3" },
    { label: "Closing", width: "28%", tone: "bg-paper-3" },
  ] as const;
  return (
    <div aria-hidden="true" data-preview-schematic="sales" className="flex flex-col gap-2">
      {bars.map((bar) => (
        <div key={bar.label} className="flex items-center gap-3">
          <span className="w-16 flex-none text-label text-ink-3">{bar.label}</span>
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-paper">
            <div className={cn("h-full rounded-full", bar.tone)} style={{ width: bar.width }} />
          </div>
        </div>
      ))}
    </div>
  );
}

function MarketingSchematic() {
  const channels = [
    { label: "Search", width: "78%" },
    { label: "Social", width: "56%" },
    { label: "Email", width: "38%" },
  ] as const;
  return (
    <div aria-hidden="true" data-preview-schematic="marketing" className="flex items-center gap-4">
      <svg width={56} height={56} viewBox="0 0 56 56" className="block flex-none">
        <circle cx={28} cy={28} r={20} fill="none" stroke="var(--color-paper-3)" strokeWidth={7} />
        <circle
          cx={28}
          cy={28}
          r={20}
          fill="none"
          stroke="var(--color-grow-line)"
          strokeWidth={7}
          strokeDasharray="48 126"
          transform="rotate(-90 28 28)"
        />
        <circle
          cx={28}
          cy={28}
          r={20}
          fill="none"
          stroke="var(--color-save-line)"
          strokeWidth={7}
          strokeDasharray="28 126"
          strokeDashoffset={-50}
          transform="rotate(-90 28 28)"
        />
      </svg>
      <div className="flex flex-1 flex-col gap-2">
        {channels.map((ch) => (
          <div key={ch.label} className="flex items-center gap-2.5">
            <span className="w-12 flex-none text-label text-ink-3">{ch.label}</span>
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-paper">
              <div className="h-full rounded-full bg-paper-3" style={{ width: ch.width }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function FinanceSchematic() {
  return (
    <div aria-hidden="true" data-preview-schematic="finance" className="flex flex-col gap-2.5">
      <svg viewBox="0 0 220 56" className="block h-14 w-full">
        <line x1={4} x2={216} y1={46} y2={46} stroke="var(--color-hair-2)" strokeWidth={1} />
        <line x1={4} x2={216} y1={24} y2={24} stroke="var(--color-hair-2)" strokeWidth={1} />
        <polyline
          points="8,40 60,35 112,31 164,28 212,24"
          fill="none"
          stroke="var(--color-save-line)"
          strokeWidth={1.75}
          strokeDasharray="4 4"
        />
        <polyline
          points="8,40 60,32 112,24 164,17 212,11"
          fill="none"
          stroke="var(--color-grow-line)"
          strokeWidth={2}
        />
      </svg>
      <div className="grid grid-cols-3 gap-2">
        <span className="h-2 rounded-full bg-paper-3" />
        <span className="h-2 rounded-full bg-paper-3" />
        <span className="h-2 rounded-full bg-save-soft" />
      </div>
    </div>
  );
}

function OperationsSchematic() {
  const tracks = [
    { label: "Today", width: "74%" },
    { label: "Open", width: "52%" },
    { label: "Routines", width: "64%" },
  ] as const;
  return (
    <div aria-hidden="true" data-preview-schematic="operations" className="flex flex-col gap-2">
      {tracks.map((track) => (
        <div
          key={track.label}
          className="flex items-center gap-3 rounded-md bg-paper px-2.5 py-1.5"
        >
          <span className="size-[7px] flex-none rounded-full bg-paper-3" />
          <span className="w-14 flex-none text-label text-ink-3">{track.label}</span>
          <span className="h-2 rounded-full bg-paper-3" style={{ width: track.width }} />
        </div>
      ))}
    </div>
  );
}

function SchematicFor({ id }: { id: BusinessAreaId }) {
  switch (id) {
    case "sales":
      return <SalesSchematic />;
    case "marketing":
      return <MarketingSchematic />;
    case "finance":
      return <FinanceSchematic />;
    case "operations":
      return <OperationsSchematic />;
  }
}

export function AreaEmptyPreview({ area, onConnect, className }: AreaEmptyPreviewProps) {
  if (!isBusinessArea(area.id)) return null;
  const copy = PREVIEW_COPY[area.id];

  return (
    <section
      aria-label={`${area.label} preview`}
      data-area-empty-preview={area.id}
      className={cn("rounded-sheet bg-paper-2 p-5 shadow-(--shadow-line)", className)}
    >
      <div className="grid grid-cols-1 items-center gap-5 sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-2">
          <div className="flex items-center gap-2 text-meta text-ink-3">
            <Icon name={copy.icon} size="s" className="text-ink-3" />
            <span>{area.label}</span>
          </div>
          <h2 className="m-0 text-title font-medium text-ink">{copy.heading}</h2>
          <p className="m-0 text-body text-ink-2">{copy.body}</p>
          <ul role="list" className="mt-1 mb-0 flex list-none flex-wrap gap-1.5 p-0">
            {copy.items.map((item) => (
              <li
                key={item}
                className="rounded-full bg-paper-3 px-2.5 py-0.5 text-label text-ink-2"
              >
                {item}
              </li>
            ))}
          </ul>
          {onConnect && (
            <div className="mt-2">
              <Button type="button" variant="quiet" size="sm" onClick={onConnect}>
                {copy.connectLabel}
              </Button>
            </div>
          )}
        </div>

        <div className="rounded-paper bg-paper/60 p-4 shadow-(--shadow-line)">
          <SchematicFor id={area.id} />
        </div>
      </div>
    </section>
  );
}
