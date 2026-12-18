// Helper state sync, banners, routine strip, and action/routine/link guards for CanvasFrame.
import type {
  CanvasFeedbackRating,
  CanvasView,
  RoutineRunStatus,
} from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { type CanvasLinkedRoutine, hasNewerUpdate, updateKeyOf } from "./canvas-host";

export interface PendingRoutineRequest {
  readonly routineId: string;
  readonly label: string;
}

export interface PendingActionRequest {
  readonly label: string;
  readonly action: string;
  readonly prompt: string;
  readonly summary?: string;
}

type SyncAction =
  | { kind: "clear" }
  | { kind: "apply"; canvas: CanvasView; nextVersion: number | null }
  | { kind: "pending"; canvas: CanvasView }
  | { kind: "clear_pending" }
  | { kind: "sync_meta"; canvas: CanvasView }
  | null;

export function nextDisplaySync(opts: {
  incoming: CanvasView | null | undefined;
  displayed: CanvasView | null;
  pending: CanvasView | null;
  dismissedKey: string | null;
  viewingVersion: number | null;
  syncedVersion: number | null;
}): SyncAction {
  const { incoming, displayed, pending, dismissedKey, viewingVersion, syncedVersion } = opts;
  if (incoming === undefined) return null;
  if (incoming === null) {
    return displayed !== null || pending !== null || dismissedKey !== null
      ? { kind: "clear" }
      : null;
  }
  const switched =
    viewingVersion !== syncedVersion &&
    (viewingVersion === null || incoming.version === viewingVersion);
  if (displayed === null || displayed.canvas_id !== incoming.canvas_id || switched) {
    return { kind: "apply", canvas: incoming, nextVersion: viewingVersion };
  }
  if (viewingVersion !== null) {
    const sameContent =
      incoming.version !== viewingVersion ||
      incoming === displayed ||
      JSON.stringify(incoming) === JSON.stringify(displayed);
    return sameContent ? null : { kind: "sync_meta", canvas: incoming };
  }
  if (!hasNewerUpdate(displayed, incoming)) {
    const changed =
      incoming !== displayed && JSON.stringify(incoming) !== JSON.stringify(displayed);
    return changed
      ? { kind: "sync_meta", canvas: incoming }
      : pending !== null
        ? { kind: "clear_pending" }
        : null;
  }
  const key = updateKeyOf(incoming);
  if (dismissedKey === key) return pending !== null ? { kind: "clear_pending" } : null;
  if (pending !== null && updateKeyOf(pending) === key) return null;
  return { kind: "pending", canvas: incoming };
}

export function routineRunWords(
  name: string,
  status: Exclude<RoutineRunStatus, "nothing">,
): string {
  return {
    started: `Running ${name} now.`,
    running: `${name} is already running.`,
    attached: `${name} will handle this in the run already waiting to start.`,
    off: `${name} is off, so it doesn't run. Turn it on first.`,
    saturated: `Atlas has too much work queued to start ${name} now. Try again in a few minutes.`,
    deduplicated: `${name} already ran for this.`,
  }[status];
}

const FEEDBACK_OPTIONS = [
  { rating: "good", label: "Good page", icon: "thup" },
  { rating: "bad", label: "Bad page", icon: "thdn" },
] as const;

export function FeedbackBar({
  feedback,
  saving,
  onRate,
}: {
  feedback: CanvasFeedbackRating | null;
  saving: boolean;
  onRate: (rating: CanvasFeedbackRating | null) => void;
}) {
  return (
    <div
      role="region"
      aria-label="Page feedback"
      className="flex items-center justify-between gap-2 pt-1 text-faint text-ink-3 select-none"
    >
      <span>How was this page?</span>
      <div className="flex items-center gap-1">
        {FEEDBACK_OPTIONS.map((option) => {
          const pressed = feedback === option.rating;
          return (
            <Button
              key={option.rating}
              variant="faint"
              size="sm"
              aria-pressed={pressed}
              disabled={saving}
              onClick={() => onRate(pressed ? null : option.rating)}
            >
              <Icon name={option.icon} size="xs" />
              {option.label}
            </Button>
          );
        })}
      </div>
    </div>
  );
}

export function LinkGuard({
  url,
  onCancel,
  onOpen,
}: {
  url: string;
  onCancel: () => void;
  onOpen: () => void;
}) {
  return (
    <div
      role="alertdialog"
      aria-label="This page wants to open a link"
      className="flex flex-col gap-2 rounded-paper bg-paper-2 p-3.5 shadow-line select-none"
    >
      <p className="m-0 text-body font-medium text-ink">This page wants to open a link</p>
      <p className="m-0 text-meta text-ink-2">
        A link can carry what the page shows. Open it only if you expected this page to send you
        there.
      </p>
      <code className="break-all rounded-inset bg-paper px-2.5 py-1.5 font-mono text-faint text-ink select-text">
        {url}
      </code>
      <div className="flex items-center justify-end gap-2">
        <Button variant="quiet" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button variant="primary" size="sm" onClick={onOpen}>
          Open link
        </Button>
      </div>
    </div>
  );
}

export function UpdateBanner({
  routineName,
  onApply,
  onDismiss,
}: {
  routineName: string | null;
  onApply: () => void;
  onDismiss: () => void;
}) {
  return (
    <div
      role="status"
      aria-label="New updates available"
      className="flex flex-wrap items-center justify-between gap-2 rounded-paper bg-paper-2 px-3.5 py-2.5 text-meta text-ink shadow-line select-none"
    >
      <span className="min-w-0 font-medium">
        New updates available
        {routineName ? ` · Updated by ${routineName}` : ""}
      </span>
      <div className="flex items-center gap-1.5">
        <Button type="button" variant="ghost" size="sm" onClick={onDismiss}>
          Dismiss
        </Button>
        <Button type="button" variant="primary" size="sm" onClick={onApply}>
          Apply latest
        </Button>
      </div>
    </div>
  );
}

export function RoutineStrip({
  routine,
  running,
  busy,
  onRun,
  onView,
}: {
  routine: CanvasLinkedRoutine;
  running: boolean;
  busy: boolean;
  onRun: () => void;
  onView: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-paper bg-paper px-3 py-1.5 text-faint text-ink-2 shadow-line select-none">
      <span className="flex min-w-0 items-center gap-1.5 truncate">
        <Icon name="repeat" size="xs" className="flex-none text-ink-3" />
        <span className="truncate select-text">Updated by {routine.name}</span>
      </span>
      <div className="flex items-center gap-1.5">
        <Button
          type="button"
          variant="quiet"
          size="sm"
          keepWidth
          disabled={busy}
          aria-busy={running || undefined}
          data-working={running ? "" : undefined}
          onClick={onRun}
        >
          {running ? "Running…" : "Run routine"}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onView}>
          View routine
        </Button>
      </div>
    </div>
  );
}

export function RoutineGuard({
  routine,
  busy,
  onCancel,
  onRun,
}: {
  routine: PendingRoutineRequest;
  busy: boolean;
  onCancel: () => void;
  onRun: () => void;
}) {
  return (
    <div
      role="alertdialog"
      aria-label="This page wants to run a routine"
      className="flex flex-col gap-2 rounded-paper bg-paper-2 p-3.5 shadow-line select-none"
    >
      <p className="m-0 text-body font-medium text-ink">This page wants to run a routine</p>
      <p className="m-0 text-meta text-ink-2 select-text">{routine.label}</p>
      <code className="break-all rounded-inset bg-paper px-2.5 py-1.5 font-mono text-faint text-ink select-text">
        {routine.routineId}
      </code>
      <div className="flex items-center justify-end gap-2">
        <Button type="button" variant="quiet" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="button" variant="primary" size="sm" disabled={busy} onClick={onRun}>
          Run routine
        </Button>
      </div>
    </div>
  );
}

export function ActionGuard({
  proposal,
  onCancel,
  onPropose,
}: {
  proposal: PendingActionRequest;
  onCancel: () => void;
  onPropose: () => void;
}) {
  return (
    <div
      role="alertdialog"
      aria-label="This page wants to propose an action"
      className="flex flex-col gap-2 rounded-paper bg-paper-2 p-3.5 shadow-line select-none"
    >
      <p className="m-0 text-body font-medium text-ink">This page wants to propose an action</p>
      <p className="m-0 text-meta font-medium text-ink-2 select-text">
        {proposal.label} · {proposal.action}
      </p>
      {proposal.summary && (
        <p className="m-0 text-meta text-ink-2 select-text">{proposal.summary}</p>
      )}
      <p className="m-0 rounded-inset bg-paper px-2.5 py-1.5 text-faint text-ink select-text">
        {proposal.prompt}
      </p>
      <div className="flex items-center justify-end gap-2">
        <Button type="button" variant="quiet" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="button" variant="primary" size="sm" onClick={onPropose}>
          Propose in Atlas
        </Button>
      </div>
    </div>
  );
}
