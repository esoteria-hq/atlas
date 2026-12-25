// Versioned History list and Roll back confirmation dialog for personal skill folders.
import { useRef } from "react";
import type { SkillRevisionView } from "../../../contract/generated";
import { Modal } from "../../components/modal";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

function formatRevisionTime(atMs: number): string {
  const when = new Date(atMs);
  if (Number.isNaN(when.getTime())) return "";
  const now = new Date();
  const timeText = when
    .toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })
    .replace(/\s?(AM|PM)$/i, (_, m: string) => ` ${m.toLowerCase()}`);
  if (when.toDateString() === now.toDateString()) return `Today, ${timeText}`;
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (when.toDateString() === yesterday.toDateString()) return `Yesterday, ${timeText}`;
  const day = when.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  return `${day}, ${timeText}`;
}

export function SkillHistoryPane({
  loading,
  revisions,
  expandedDiffId,
  offline,
  onToggleDiff,
  onRequestRollback,
}: {
  loading: boolean;
  revisions: readonly SkillRevisionView[];
  expandedDiffId: string | null;
  offline: boolean;
  onToggleDiff: (id: string) => void;
  onRequestRollback: (revision: SkillRevisionView) => void;
}) {
  if (loading) {
    return (
      <div className="rounded-paper bg-paper p-4 text-faint text-ink-3 shadow-line">
        Loading history…
      </div>
    );
  }
  if (revisions.length === 0) {
    return (
      <div className="rounded-paper bg-paper p-4 text-meta text-ink-3 shadow-line">
        No saved edits yet. Saving a file creates a snapshot here so you can roll back anytime.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-faint text-ink-3">
        Every save keeps a snapshot of this skill&apos;s folder. Rolling back restores the files to
        how they were before that change.
      </p>
      <div className="flex flex-col gap-2">
        {revisions.map((rev, index) => {
          const expanded = expandedDiffId === rev.id;
          return (
            <article
              key={rev.id}
              className="flex flex-col gap-2 rounded-paper bg-paper p-3.5 shadow-line"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="text-body font-medium text-ink">{rev.line}</span>
                  <span className="text-faint text-ink-3 tabular-nums">
                    {formatRevisionTime(rev.at_ms)}
                    {index === 0 ? " · Current" : ""}
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  {rev.diff.length > 0 && (
                    <Button variant="ghost" size="sm" onClick={() => onToggleDiff(rev.id)}>
                      {expanded ? "Hide diff" : "Changes"}
                    </Button>
                  )}
                  {rev.restorable && (
                    <Button
                      variant="quiet"
                      size="sm"
                      disabled={offline}
                      onClick={() => onRequestRollback(rev)}
                    >
                      Roll back
                    </Button>
                  )}
                </div>
              </div>

              {rev.paths.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {rev.paths.map((path) => (
                    <code
                      key={path}
                      className="rounded-full bg-paper-2 px-2 py-0.5 font-mono text-[11px] text-ink-3 shadow-line"
                    >
                      {path}
                    </code>
                  ))}
                </div>
              )}

              {expanded && rev.diff.length > 0 && (
                <div className="overflow-x-auto rounded-inset bg-paper-2 p-2.5 font-mono text-[11.5px] leading-[1.5] shadow-line">
                  {rev.diff.map((line, lineIdx) => (
                    <div
                      key={`${rev.id}-${lineIdx}`}
                      className={cn(
                        "rounded px-1.5 py-0.5 whitespace-pre-wrap",
                        line.startsWith("+")
                          ? "bg-paper-3 text-ink"
                          : line.startsWith("-")
                            ? "bg-paper text-ink-3"
                            : "text-ink-3",
                      )}
                    >
                      {line}
                    </div>
                  ))}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}

export function RollbackConfirmModal({
  revision,
  busy,
  onCancel,
  onConfirm,
}: {
  revision: SkillRevisionView;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  return (
    <Modal
      size="sm"
      title="Roll back this skill?"
      initialFocusRef={cancelRef}
      onClose={onCancel}
      foot={
        <>
          <Button ref={cancelRef} variant="quiet" disabled={busy} onClick={onCancel}>
            Cancel
          </Button>
          <Button variant="primary" disabled={busy} onClick={onConfirm}>
            {busy ? "Rolling back" : "Roll back"}
          </Button>
        </>
      }
    >
      <p className="m-0 text-body text-ink-2">
        This puts the skill&apos;s files back to how they were before this change. Your current
        files stay saved in History.
      </p>
      <div className="flex flex-col gap-2 rounded-paper bg-paper p-3 text-faint text-ink-2 shadow-line">
        <span>
          <strong className="font-medium text-ink">Change:</strong> {revision.line}
        </span>
        {revision.paths.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {revision.paths.map((p) => (
              <code
                key={p}
                className="rounded-full bg-paper-2 px-2 py-0.5 font-mono text-[11px] text-ink-3 shadow-line"
              >
                {p}
              </code>
            ))}
          </div>
        )}
      </div>
    </Modal>
  );
}
