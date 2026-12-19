// Turn checkpoint undo and Push / Create PR controls for the Atlas Code Changes tab.
import { useState } from "react";
import type {
  CodeGitActionKind,
  CodeGitActionResult,
  CodeTurnCheckpointView,
} from "../../../contract/generated";
import { useCodeRestoreCheckpoint, useCodeSessionCheckpoints } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

export type GitActionExtras = {
  paths?: string[];
  message?: string;
  title?: string;
  body?: string;
  draft?: boolean;
};

const errorWords = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback;

function checkpointLabel(checkpoint: CodeTurnCheckpointView): string {
  const label = checkpoint.label?.trim();
  return label ? `Turn ${checkpoint.turn_index}: ${label}` : `Turn ${checkpoint.turn_index}`;
}

/** 1-click Undo turn button (with a turn picker when multiple checkpoints exist). */
export function UndoTurnControl({
  sessionId,
  onRestored,
}: {
  sessionId: string;
  onRestored: () => void;
}) {
  const checkpointsQuery = useCodeSessionCheckpoints(sessionId);
  const restore = useCodeRestoreCheckpoint();
  const [pickedId, setPickedId] = useState<string | null>(null);

  const checkpoints = checkpointsQuery.data?.checkpoints ?? [];
  if (checkpoints.length === 0) return null;

  const active =
    checkpoints.find((item) => item.checkpoint_id === pickedId) ?? checkpoints[0] ?? null;
  if (!active) return null;

  const undo = async () => {
    const res = await attempt(
      restore.mutateAsync({ session_id: sessionId, checkpoint_id: active.checkpoint_id }),
    );
    if (!res.ok) {
      toast(errorWords(res.error, "Atlas couldn't restore that turn checkpoint."));
      return;
    }
    const done = res.value;
    if ("summary" in done) {
      toast(done.summary || "Restored workspace to previous turn.");
    } else {
      toast("Restored workspace to previous turn.");
    }
    setPickedId(null);
    onRestored();
  };

  return (
    <div data-code-undo-turn="" className="flex items-center gap-1">
      {checkpoints.length > 1 && (
        <select
          aria-label="Turn checkpoint"
          value={active.checkpoint_id}
          disabled={restore.isPending}
          onChange={(event) => setPickedId(event.target.value)}
          className="h-[26px] max-w-[160px] truncate rounded-md bg-paper px-1.5 text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none"
        >
          {checkpoints.map((cp) => (
            <option key={cp.checkpoint_id} value={cp.checkpoint_id}>
              {checkpointLabel(cp)}
            </option>
          ))}
        </select>
      )}
      <Button
        type="button"
        variant="faint"
        size="sm"
        disabled={restore.isPending}
        title={`Restore ${checkpointLabel(active)}`}
        onClick={() => void undo()}
      >
        <Icon name="undo" size="xs" />
        Undo turn
      </Button>
    </div>
  );
}

/** Quiet Push and Create PR actions below the Commit bar in ChangesTab. */
export function PushAndPrBar({
  busy,
  onRun,
}: {
  busy: boolean;
  onRun: (kind: CodeGitActionKind, more: GitActionExtras) => Promise<CodeGitActionResult | null>;
}) {
  const [creatingPr, setCreatingPr] = useState(false);
  const [prTitle, setPrTitle] = useState("");
  const [prBanner, setPrBanner] = useState<{ url: string | null; summary: string } | null>(null);

  const push = async () => {
    await onRun("push", {});
  };

  const submitPr = async () => {
    const title = prTitle.trim();
    if (!title) return;
    const done = await onRun("create_pr", { title });
    if (!done) return;
    setPrTitle("");
    setCreatingPr(false);
    setPrBanner({ url: done.pr_url ?? null, summary: done.summary || "Pull request created." });
  };

  return (
    <div
      data-code-git-remote=""
      className="flex flex-none flex-col gap-1.5 border-t border-hair-2 bg-paper-2 px-3 py-1.5"
    >
      <div className="flex items-center gap-1.5">
        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => void push()}>
          <Icon name="upload" size="xs" />
          Push
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          aria-expanded={creatingPr}
          disabled={busy}
          onClick={() => setCreatingPr((open) => !open)}
        >
          <Icon name="link" size="xs" />
          Create PR
        </Button>
      </div>
      {creatingPr && (
        <form
          aria-label="Create pull request"
          className="flex items-center gap-1.5"
          onSubmit={(event) => {
            event.preventDefault();
            void submitPr();
          }}
        >
          <input
            type="text"
            aria-label="Pull request title"
            placeholder="Pull request title"
            value={prTitle}
            onChange={(event) => setPrTitle(event.target.value)}
            className="h-[28px] min-w-0 flex-1 rounded-md bg-paper px-2.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
          />
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={busy}
            onClick={() => setCreatingPr(false)}
          >
            Cancel
          </Button>
          <Button type="submit" size="sm" variant="primary" disabled={busy || !prTitle.trim()}>
            Submit PR
          </Button>
        </form>
      )}
      {prBanner && (
        <div
          data-code-pr-banner=""
          role="status"
          className="flex min-w-0 items-center gap-2 rounded-md border border-hair bg-paper px-2.5 py-1.5 text-faint text-ink-2"
        >
          <span className="min-w-0 flex-1 truncate">
            {prBanner.url ? (
              <a
                href={prBanner.url}
                target="_blank"
                rel="noreferrer"
                className="font-mono text-ink underline"
              >
                {prBanner.url}
              </a>
            ) : (
              prBanner.summary
            )}
          </span>
          <Button type="button" size="sm" variant="ghost" onClick={() => setPrBanner(null)}>
            Dismiss
          </Button>
        </div>
      )}
    </div>
  );
}
