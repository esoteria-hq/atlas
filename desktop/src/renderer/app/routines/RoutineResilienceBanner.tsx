// Pre-flight connector guidance and per-source resilience status chips for routines.
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

type PreflightBlockerKind =
  "missing_connector" | "reconnect_required" | "local_device_offline" | "warning";

interface PreflightBlockerItem {
  kind: PreflightBlockerKind;
  connector_id: string;
  label: string;
  message: string;
}

export interface PreflightReportView {
  ready: boolean;
  missing_connectors: string[];
  needs_local_device: boolean;
  blockers: PreflightBlockerItem[];
  warnings: string[];
}

type SourceHealthStatus =
  "healthy" | "backoff" | "isolated" | "paused_recommended" | "needs_reconnect";

interface SourceHealthItem {
  source_key: string;
  status: SourceHealthStatus;
  consecutive_blocks: number;
  consecutive_transient: number;
  backoff_until: number | null;
  isolated_reason: string | null;
  last_error: string;
  updated_at: number;
}

export interface RoutineResilienceView {
  routine_id: string;
  auto_pause_recommended: boolean;
  pause_notice: string;
  needs_reconnect: boolean;
  active_sources: string[];
  isolated_sources: string[];
  sources: SourceHealthItem[];
}

function statusChipLabel(source: SourceHealthItem): string {
  if (source.status === "paused_recommended") {
    return `${source.source_key}: paused (${source.consecutive_blocks} blocks)`;
  }
  if (source.status === "needs_reconnect") {
    return `${source.source_key}: reconnect needed`;
  }
  if (source.status === "backoff") {
    const count = Math.max(source.consecutive_transient, source.consecutive_blocks);
    return count > 0
      ? `${source.source_key}: backing off (${count})`
      : `${source.source_key}: backing off`;
  }
  if (source.status === "isolated") {
    return `${source.source_key}: isolated`;
  }
  return `${source.source_key}: active`;
}

export function RoutinePreflightBanner({
  report,
  onOpenConnectors,
}: {
  report: PreflightReportView | null | undefined;
  onOpenConnectors?: (() => void) | undefined;
}) {
  if (!report || (report.ready && report.warnings.length === 0 && report.blockers.length === 0)) {
    return null;
  }
  const hasMissing = report.missing_connectors.length > 0;
  return (
    <section
      aria-label="Routine pre-flight check"
      role="status"
      className="flex flex-col gap-2.5 rounded-[14px] bg-paper-2 p-3.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 text-meta font-medium text-ink">
          <Icon name={hasMissing ? "plug" : "computer"} size="s" />
          <span>
            {hasMissing
              ? "Connect missing sources before running"
              : "Local Mac needed when this routine runs"}
          </span>
        </div>
        {hasMissing && onOpenConnectors && (
          <Button variant="ghost" size="sm" onClick={onOpenConnectors}>
            Open Connectors
          </Button>
        )}
      </div>

      {report.blockers.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
          {report.blockers.map((blocker) => (
            <li
              key={`${blocker.kind}:${blocker.connector_id}`}
              className="flex items-center justify-between gap-2 rounded-[6px] bg-paper-3 px-2.5 py-1.5 text-faint text-ink-2"
            >
              <span>{blocker.message}</span>
              <span
                className={cn(
                  "rounded-[6px] px-2 py-0.5 text-label font-medium whitespace-nowrap",
                  blocker.kind === "local_device_offline"
                    ? "bg-paper-2 text-ink-2"
                    : "bg-paper-2 text-ink border border-hair",
                )}
              >
                {blocker.label}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function RoutineResilienceBanner({
  resilience,
  onResume,
  onOpenConnectors,
}: {
  resilience: RoutineResilienceView | null | undefined;
  onResume?: (() => void) | undefined;
  onOpenConnectors?: (() => void) | undefined;
}) {
  if (!resilience) return null;
  const hasDegraded =
    resilience.auto_pause_recommended ||
    resilience.needs_reconnect ||
    resilience.isolated_sources.length > 0;
  if (!hasDegraded) return null;

  return (
    <section
      aria-label="Routine resilience status"
      className="flex flex-col gap-2.5 rounded-[14px] bg-paper-2 p-3.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      {resilience.auto_pause_recommended && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-hair bg-paper-3 px-3 py-2 text-meta text-ink"
        >
          <span className="flex items-center gap-2 font-medium">
            <Icon name="pause" size="s" />
            <span>
              {resilience.pause_notice ||
                "Website blocked this routine 5 times in a row. Paused to avoid lockouts; resume when ready."}
            </span>
          </span>
          {onResume && (
            <Button variant="quiet" size="sm" onClick={onResume}>
              Resume routine
            </Button>
          )}
        </div>
      )}

      {resilience.needs_reconnect && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] bg-paper-3 px-3 py-2 text-meta text-ink"
        >
          <span className="flex items-center gap-2">
            <Icon name="plug" size="s" />
            <span>A source needs reconnecting. Other healthy sources keep running.</span>
          </span>
          {onOpenConnectors && (
            <Button variant="ghost" size="sm" onClick={onOpenConnectors}>
              Reconnect
            </Button>
          )}
        </div>
      )}

      {resilience.sources.length > 0 && (
        <div className="flex flex-wrap gap-1.5" role="list" aria-label="Source health status">
          {resilience.sources.map((source) => {
            const healthy = source.status === "healthy";
            return (
              <span
                key={source.source_key}
                role="listitem"
                className={cn(
                  "rounded-[6px] px-2 py-0.5 text-label font-medium whitespace-nowrap",
                  healthy ? "bg-paper-3 text-ink-2" : "bg-paper-2 text-ink border border-hair",
                )}
              >
                {statusChipLabel(source)}
              </span>
            );
          })}
        </div>
      )}
    </section>
  );
}
