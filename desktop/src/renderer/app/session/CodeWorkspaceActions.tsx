// Turn checkpoint undo, worktree merge, pane tab, PR status hook, and Push / Create PR controls.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import type {
  CodeGitActionKind,
  CodeGitActionResult,
  CodePrCheckRun,
  CodePrCreateParams,
  CodePrInfo,
  CodePrMergeParams,
  CodePrReplyParams,
  CodePrResolveThreadParams,
  CodePrReviewThread,
  CodeSessionGitActionParams,
  CodeTurnCheckpointView,
} from "../../../contract/generated";
import {
  useCodeGitAction,
  useCodeGitStatus,
  useCodeGitWorktrees,
  useCodeRestoreCheckpoint,
  useCodeSessionCheckpoints,
} from "../../api/code-sessions";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { FIELD_LOOK } from "../../components/ui/field";
import { useWatchedPrState } from "../../store/code-pr-watcher";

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

/** Read PR metadata, CI checks, and review threads for the current session branch. */
export function useCodePrStatus(
  sessionId: string | null,
  options: { enabled?: boolean; includeLogs?: boolean } = {},
) {
  const engine = useEngine();
  const includeLogs = options.includeLogs ?? true;
  return useQuery({
    queryKey: ["code_pr.status", sessionId ?? "", includeLogs ? "full" : "summary"] as const,
    queryFn: () =>
      engine.request("code_pr.status", { session_id: sessionId ?? "", include_logs: includeLogs }),
    enabled: (options.enabled ?? true) && sessionId !== null,
    staleTime: 15_000,
  });
}

/** Mutations for creating, replying to, resolving threads on, and merging a branch PR. */
export function useCodePrMutations(sessionId: string) {
  const engine = useEngine();
  const queries = useQueryClient();
  const refreshPr = () => {
    void queries.invalidateQueries({ queryKey: ["code_pr.status", sessionId] });
  };
  const refreshPrAndGit = () => {
    refreshPr();
    void queries.invalidateQueries({ queryKey: ["code_git.status", sessionId] });
  };
  return {
    create: useMutation({
      mutationFn: (params: Omit<CodePrCreateParams, "request_key">) =>
        engine.once("code_pr.create", params),
      onSuccess: refreshPrAndGit,
    }),
    reply: useMutation({
      mutationFn: (params: Omit<CodePrReplyParams, "request_key">) =>
        engine.once("code_pr.reply", params),
      onSuccess: refreshPr,
    }),
    resolve: useMutation({
      mutationFn: (params: Omit<CodePrResolveThreadParams, "request_key">) =>
        engine.once("code_pr.resolve_thread", params),
      onSuccess: refreshPr,
    }),
    merge: useMutation({
      mutationFn: (params: Omit<CodePrMergeParams, "request_key">) =>
        engine.once("code_pr.merge", params),
      onSuccess: refreshPrAndGit,
    }),
  };
}

/** Label + optional `#number` chip, failing-CI dot, and live watching indicator for the PR tab. */
export function CodePrTabLabel({ sessionId, enabled }: { sessionId: string; enabled: boolean }) {
  const summary = useCodePrStatus(sessionId, { enabled, includeLogs: false });
  const watchState = useWatchedPrState(sessionId);
  const okData = summary.data?.status === "ok" ? summary.data : null;
  const watchSnap = watchState.watching ? watchState.lastSnapshot : null;
  const prNumber = okData ? (okData.pr?.number ?? null) : (watchSnap?.prNumber ?? null);
  const hasFail = okData
    ? okData.checks.some((check) => check.state === "fail")
    : (watchSnap?.failCount ?? 0) > 0;
  return (
    <>
      <span>PR</span>
      {prNumber !== null && (
        <span
          data-tab-count=""
          className="rounded-full bg-paper-2 px-1.5 py-0.5 font-mono text-[10px] leading-none text-ink-3"
        >
          #{prNumber}
        </span>
      )}
      {hasFail && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-ink" />}
      {watchState.watching && (
        <span
          aria-hidden="true"
          data-pr-watching=""
          title={watchState.statusLine || "Watching CI"}
          className="h-1.5 w-1.5 rounded-full border border-ink bg-paper-2"
        />
      )}
    </>
  );
}

/** Run one PR mutation, toast its outcome, and call `onSuccess` when it succeeds. */
export async function runPrOp<T extends object>(
  work: () => Promise<T>,
  failWords: string,
  okWords: string,
  onSuccess: () => void,
): Promise<boolean> {
  const res = await attempt(work());
  if (!res.ok) {
    toast(errorWords(res.error, failWords));
    return false;
  }
  const done = res.value as { ok?: boolean; summary?: string };
  if (done.ok === false) {
    toast(done.summary || failWords);
    return false;
  }
  toast(done.summary || okWords);
  onSuccess();
  return true;
}

/** Build a focused prompt with failing CI check names and log excerpts for the active agent. */
export function buildFixFailingCiPrompt(
  pr: CodePrInfo,
  failingChecks: readonly CodePrCheckRun[],
): string {
  const blocks = failingChecks.map((check) => {
    const lines = [`- ${check.name} (${check.conclusion})`];
    if (check.details_url) lines.push(`  URL: ${check.details_url}`);
    if (check.failed_log) lines.push("  Log excerpt:", "  ```", check.failed_log, "  ```");
    return lines.join("\n");
  });
  return [
    `Fix the failing CI checks on PR #${pr.number} (${pr.title}, branch ${pr.head_branch}):`,
    "",
    ...blocks,
    "",
    "Diagnose the root cause, fix the code or tests, and run the failing checks locally to verify.",
  ].join("\n");
}

/** Build a focused prompt for a PR review thread so the active agent can address it. */
export function buildAddressThreadPrompt(pr: CodePrInfo, thread: CodePrReviewThread): string {
  const location = thread.line ? `${thread.path}:${thread.line}` : thread.path || "PR comment";
  const notes = (thread.comments ?? []).map((comment) => `@${comment.author}: ${comment.body}`);
  return [
    `Address this review thread on PR #${pr.number} at ${location}:`,
    "",
    ...notes,
    "",
    "Make the requested fix cleanly and run the relevant checks to verify.",
  ].join("\n");
}

/** Tab button in the Code workspace header strip. */
export function CodePaneTab({
  selected,
  onSelect,
  children,
}: {
  selected: boolean;
  onSelect: () => void;
  children: ReactNode;
}) {
  return (
    <button
      data-raw="tab"
      type="button"
      role="tab"
      aria-selected={selected}
      onClick={onSelect}
      className={cn(
        "relative inline-flex min-w-0 items-center gap-1.5 px-0.5 text-meta font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ink",
        selected ? "text-ink" : "text-ink-3 hover:text-ink",
      )}
    >
      {children}
      {selected && (
        <span
          aria-hidden="true"
          className="absolute inset-x-0 bottom-0 h-[2px] rounded-t-full bg-ink"
        />
      )}
    </button>
  );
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
        <Select
          className="max-w-[160px]"
          size="sm"
          aria-label="Turn checkpoint"
          value={active.checkpoint_id}
          disabled={restore.isPending}
          onChange={(event) => setPickedId(event.target.value)}
        >
          {checkpoints.map((cp) => (
            <option key={cp.checkpoint_id} value={cp.checkpoint_id}>
              {checkpointLabel(cp)}
            </option>
          ))}
        </Select>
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

function isGitActionPayload(
  value: Record<string, unknown>,
): value is Omit<CodeSessionGitActionParams, "request_key"> {
  return typeof value.action === "string";
}

/** Build a `code_git.action` payload including `revert_hunk` and `merge_worktree` actions. */
export function buildExtendedGitActionParams(
  params: Omit<CodeSessionGitActionParams, "request_key" | "action"> & {
    action: CodeGitActionKind | "revert_hunk" | "merge_worktree";
    patch?: string;
  },
): Omit<CodeSessionGitActionParams, "request_key"> {
  const raw: Record<string, unknown> = { ...params };
  if (isGitActionPayload(raw)) return raw;
  return { action: "stage" };
}

/** 1-click Merge button with inline confirmation for secondary (non-main) git worktrees. */
export function MergeWorktreeControl({
  sessionId,
  busy = false,
}: {
  sessionId: string;
  busy?: boolean;
}) {
  const treesQuery = useCodeGitWorktrees(sessionId);
  const statusQuery = useCodeGitStatus(sessionId);
  const action = useCodeGitAction();
  const [arming, setArming] = useState(false);

  const worktrees = (treesQuery.data?.worktrees ?? []).filter((entry) => !entry.is_bare);
  if (worktrees.length < 2) return null;

  const activeRoot = treesQuery.data?.root || statusQuery.data?.root || "";
  const activeBranch = statusQuery.data?.branch ?? null;
  const current =
    worktrees.find((wt) => activeRoot && wt.path === activeRoot) ??
    worktrees.find((wt) => !wt.is_main && wt.branch && wt.branch === activeBranch) ??
    null;

  if (!current || current.is_main || !current.branch) return null;

  const branch = current.branch;
  const mainBranch = worktrees.find((wt) => wt.is_main)?.branch || "main";
  const pending = busy || action.isPending;

  const confirmMerge = async () => {
    setArming(false);
    const payload = buildExtendedGitActionParams({
      session_id: sessionId,
      action: "merge_worktree",
      branch,
      worktree_path: current.path,
    });
    const res = await attempt(action.mutateAsync(payload));
    if (!res.ok) {
      toast(errorWords(res.error, `Atlas couldn't merge ${branch} into ${mainBranch}.`));
      return;
    }
    const done = res.value;
    if ("ok" in done && !done.ok) {
      toast(done.summary || `Git couldn't merge ${branch} into ${mainBranch}.`);
      return;
    }
    toast(("summary" in done && done.summary) || `Merged ${branch} into ${mainBranch}.`);
    void treesQuery.refetch();
    void statusQuery.refetch();
  };

  return (
    <div data-code-merge-worktree="" className="flex flex-none items-center gap-1">
      {arming ? (
        <>
          <Button
            type="button"
            size="sm"
            variant="primary"
            disabled={pending}
            onClick={() => void confirmMerge()}
          >
            Merge into {mainBranch}?
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={pending}
            onClick={() => setArming(false)}
          >
            Cancel
          </Button>
        </>
      ) : (
        <Button
          type="button"
          size="sm"
          variant="ghost"
          disabled={pending}
          title={`Merge ${branch} into ${mainBranch}`}
          onClick={() => setArming(true)}
        >
          <Icon name="layers" size="xs" />
          Merge
        </Button>
      )}
    </div>
  );
}

/** Quiet Push, Create PR / PR #N, and worktree merge actions below the Commit bar in ChangesTab. */
export function PushAndPrBar({
  sessionId,
  busy,
  onOpenPrTab,
  onRun,
}: {
  sessionId?: string;
  busy: boolean;
  onOpenPrTab?: () => void;
  onRun: (kind: CodeGitActionKind, more: GitActionExtras) => Promise<CodeGitActionResult | null>;
}) {
  const prSummary = useCodePrStatus(sessionId ?? null, {
    enabled: Boolean(sessionId && onOpenPrTab),
    includeLogs: false,
  });
  const prNumber = prSummary.data?.status === "ok" ? (prSummary.data.pr?.number ?? null) : null;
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
        {prNumber != null && onOpenPrTab ? (
          <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={onOpenPrTab}>
            <Icon name="link" size="xs" />
            PR #{prNumber}
          </Button>
        ) : (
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
        )}
        {sessionId && <MergeWorktreeControl sessionId={sessionId} busy={busy} />}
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
            className={`${FIELD_LOOK} h-[28px] min-w-0 flex-1 px-2.5 text-meta`}
          />
          {onOpenPrTab && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => {
                setCreatingPr(false);
                onOpenPrTab();
              }}
            >
              PR tab
            </Button>
          )}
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
          {onOpenPrTab && (
            <Button type="button" size="sm" variant="ghost" onClick={onOpenPrTab}>
              Open PR
            </Button>
          )}
          <Button type="button" size="sm" variant="ghost" onClick={() => setPrBanner(null)}>
            Dismiss
          </Button>
        </div>
      )}
    </div>
  );
}
