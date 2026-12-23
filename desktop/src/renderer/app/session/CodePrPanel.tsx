// Calm PR & CI finish-line panel for Atlas Code: create PR when none exists, inspect PR metadata,
// CI check runs with expandable failing logs, GraphQL review threads with inline reply & resolve,
// merge control, and 1-click handoff to the active agent composer.
import { useStore } from "@nanostores/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import type {
  CodePrCheckRun,
  CodePrCreateParams,
  CodePrInfo,
  CodePrMergeMethod,
  CodePrMergeParams,
  CodePrReplyParams,
  CodePrResolveThreadParams,
  CodePrReviewThread,
  CodePrState,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { FIELD_GROUP, FIELD_LABEL, FIELD_LOOK } from "../../components/ui/field";
import { Select } from "../../components/ui/select";
import { Switch } from "../../components/ui/switch";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useBoxHandles } from "./box-handle";
import { useChatStores } from "./chat-context";

export const CODE_PR_STATUS_KEY = (sessionId: string | null, includeLogs = true) =>
  ["code_pr.status", sessionId ?? "", includeLogs ? "full" : "summary"] as const;

export function useCodePrStatus(
  sessionId: string | null,
  options: { enabled?: boolean; includeLogs?: boolean } = {},
) {
  const engine = useEngine();
  const includeLogs = options.includeLogs ?? true;
  return useQuery({
    queryKey: CODE_PR_STATUS_KEY(sessionId, includeLogs),
    queryFn: () =>
      engine.request("code_pr.status", {
        session_id: sessionId ?? "",
        include_logs: includeLogs,
      }),
    enabled: (options.enabled ?? true) && sessionId !== null,
    staleTime: 15_000,
  });
}

function useCodePrCreate(sessionId: string) {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodePrCreateParams, "request_key">) =>
      engine.once("code_pr.create", params),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["code_pr.status", sessionId] });
      void queries.invalidateQueries({ queryKey: ["code_git.status", sessionId] });
    },
  });
}

function useCodePrReply(sessionId: string) {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodePrReplyParams, "request_key">) =>
      engine.once("code_pr.reply", params),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["code_pr.status", sessionId] });
    },
  });
}

function useCodePrResolveThread(sessionId: string) {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodePrResolveThreadParams, "request_key">) =>
      engine.once("code_pr.resolve_thread", params),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["code_pr.status", sessionId] });
    },
  });
}

function useCodePrMerge(sessionId: string) {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (params: Omit<CodePrMergeParams, "request_key">) =>
      engine.once("code_pr.merge", params),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["code_pr.status", sessionId] });
      void queries.invalidateQueries({ queryKey: ["code_git.status", sessionId] });
    },
  });
}

const errorWords = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback;

/** Build a focused prompt with failing CI check names and log excerpts for the active agent. */
export function buildFixFailingCiPrompt(
  pr: CodePrInfo,
  failingChecks: readonly CodePrCheckRun[],
): string {
  const header = `Fix the failing CI checks on PR #${pr.number} (${pr.title}, branch ${pr.head_branch}):`;
  const blocks = failingChecks.map((check) => {
    const lines = [`- ${check.name} (${check.conclusion || check.state})`];
    if (check.details_url) lines.push(`  URL: ${check.details_url}`);
    if (check.failed_log) {
      lines.push("  Log excerpt:", "  ```", check.failed_log, "  ```");
    }
    return lines.join("\n");
  });
  return [
    header,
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

function prStateLabel(state: CodePrState): string {
  if (state === "draft") return "Draft";
  if (state === "merged") return "Merged";
  if (state === "closed") return "Closed";
  return "Open";
}

function reviewDecisionLabel(decision: string | null | undefined): string | null {
  if (decision === "APPROVED") return "Approved";
  if (decision === "CHANGES_REQUESTED") return "Changes requested";
  if (decision === "REVIEW_REQUIRED") return "Review required";
  return null;
}

function mergeMethodLabel(method: CodePrMergeMethod): string {
  if (method === "merge") return "Merge commit";
  if (method === "rebase") return "Rebase & merge";
  return "Squash & merge";
}

function parseMergeMethod(value: string): CodePrMergeMethod {
  if (value === "merge" || value === "rebase") return value;
  return "squash";
}

function checkBucketLabel(check: CodePrCheckRun): string {
  if (check.bucket === "pass") return "Passed";
  if (check.bucket === "fail") return "Failed";
  if (check.bucket === "neutral") return "Skipped";
  return "Pending";
}

function unavailableTitle(status: string): string {
  if (status === "gh_missing") return "GitHub CLI isn't installed";
  if (status === "gh_auth_required") return "Sign in to GitHub CLI";
  if (status === "not_git_repo") return "No git branch active";
  return "Pull request status unavailable";
}

export function CodePrPanel({
  sessionId,
  onComment,
}: {
  sessionId: string;
  onComment?: ((text: string) => void) | undefined;
}) {
  const box = useBoxHandles();
  const chatStore = useChatStores().chat;
  const chatState = useStore(chatStore.$chat);
  const statusQuery = useCodePrStatus(sessionId, { enabled: true, includeLogs: true });
  const createPr = useCodePrCreate(sessionId);
  const replyMutation = useCodePrReply(sessionId);
  const resolveMutation = useCodePrResolveThread(sessionId);
  const mergeMutation = useCodePrMerge(sessionId);

  const [expandedLogs, setExpandedLogs] = useState<Readonly<Record<string, boolean>>>({});
  const [mergeMethod, setMergeMethod] = useState<CodePrMergeMethod>("squash");
  const [armingMerge, setArmingMerge] = useState(false);

  const handOffToAgent = (prompt: string, fromLabel: string) => {
    if (onComment) {
      onComment(prompt);
      toast(`Sent ${fromLabel.toLowerCase()} prompt to chat.`);
      return;
    }
    if (box?.put(prompt, fromLabel)) {
      box.focus();
      toast(`Loaded ${fromLabel.toLowerCase()} prompt into composer.`);
      return;
    }
    if (
      typeof chatStore.send === "function" &&
      chatState.sessionId === sessionId &&
      chatState.connection === "open" &&
      chatStore.send(prompt)
    ) {
      toast(`Sent ${fromLabel.toLowerCase()} prompt to chat.`);
      return;
    }
    void navigator.clipboard?.writeText(prompt);
    toast("Copied prompt. Paste it into your message.");
  };

  if (statusQuery.isError) {
    return (
      <div className="flex flex-1 flex-col gap-3 p-sheet">
        <p role="alert" className="m-0 text-meta text-ink-3">
          {errorWords(statusQuery.error, "Atlas couldn't read this branch's pull request.")}
        </p>
        <div>
          <Button
            type="button"
            variant="quiet"
            size="sm"
            onClick={() => void statusQuery.refetch()}
          >
            <Icon name="reload" size="xs" />
            Retry
          </Button>
        </div>
      </div>
    );
  }

  if (!statusQuery.data) {
    return (
      <div className="p-sheet">
        <Skeleton />
      </div>
    );
  }

  const data = statusQuery.data;

  if (data.status === "no_pr") {
    return (
      <CreatePrView
        sessionId={sessionId}
        branch={data.branch ?? null}
        defaultBaseBranch={data.default_base_branch ?? "main"}
        busy={createPr.isPending}
        refreshing={statusQuery.isFetching}
        onRefresh={() => void statusQuery.refetch()}
        onCreate={async (fields) => {
          const res = await attempt(
            createPr.mutateAsync({
              session_id: sessionId,
              title: fields.title,
              body: fields.body,
              base_branch: fields.baseBranch || null,
              draft: fields.draft,
            }),
          );
          if (!res.ok) {
            toast(errorWords(res.error, "Atlas couldn't create the pull request."));
            return false;
          }
          const done = res.value;
          if ("ok" in done && !done.ok) {
            toast(done.summary || "GitHub CLI couldn't create the pull request.");
            return false;
          }
          toast(("summary" in done && done.summary) || "Created pull request.");
          void statusQuery.refetch();
          return true;
        }}
      />
    );
  }

  if (data.status !== "ok" || !data.pr) {
    return (
      <div data-code-pr-unavailable="" className="flex flex-1 flex-col gap-3 p-3.5">
        <div className="flex flex-col gap-2 rounded-paper border border-hair bg-paper-2 p-4">
          <div className="flex items-center gap-2 text-body font-medium text-ink">
            <Icon name="info" size="s" className="text-ink-3" />
            <span>{unavailableTitle(data.status)}</span>
          </div>
          {data.detail && <p className="m-0 text-meta text-ink-3">{data.detail}</p>}
          <div className="pt-1">
            <Button
              type="button"
              variant="quiet"
              size="sm"
              disabled={statusQuery.isFetching}
              onClick={() => void statusQuery.refetch()}
            >
              <Icon name="reload" size="xs" />
              Refresh
            </Button>
          </div>
        </div>
      </div>
    );
  }

  const pr = data.pr;
  const checks = data.checks ?? [];
  const threads = data.threads ?? [];
  const failingChecks = checks.filter((check) => check.bucket === "fail");
  const passedCount = checks.filter((check) => check.bucket === "pass").length;
  const pendingCount = checks.filter((check) => check.bucket === "pending").length;
  const unresolvedThreads = threads.filter((thread) => !thread.is_resolved);
  const sortedThreads = [...threads].sort((a, b) => Number(a.is_resolved) - Number(b.is_resolved));
  const decisionText = reviewDecisionLabel(pr.review_decision);
  const canMerge = pr.state === "open" && pr.mergeable !== "CONFLICTING";

  const confirmMerge = async () => {
    setArmingMerge(false);
    const res = await attempt(
      mergeMutation.mutateAsync({ session_id: sessionId, method: mergeMethod }),
    );
    if (!res.ok) {
      toast(errorWords(res.error, "Atlas couldn't merge the pull request."));
      return;
    }
    const done = res.value;
    if ("ok" in done && !done.ok) {
      toast(done.summary || "GitHub CLI couldn't merge the pull request.");
      return;
    }
    toast(("summary" in done && done.summary) || "Merged pull request.");
    void statusQuery.refetch();
  };

  return (
    <div data-code-pr-panel="" className="flex min-h-0 flex-1 flex-col overflow-y-auto p-3.5">
      <div className="flex flex-col gap-4">
        <section
          aria-label="Pull request summary"
          className="flex flex-col gap-2.5 rounded-paper border border-hair bg-paper-2 p-3.5"
        >
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <span className="font-mono text-meta font-medium text-ink">#{pr.number}</span>
            <span
              data-pr-state={pr.state}
              className={cn(
                "rounded-full px-2 py-0.5 text-faint font-medium",
                pr.state === "merged"
                  ? "bg-ink text-paper-2"
                  : pr.state === "open"
                    ? "bg-paper-3 text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]"
                    : "bg-paper text-ink-3 shadow-[inset_0_0_0_1px_var(--color-hair)]",
              )}
            >
              {prStateLabel(pr.state)}
            </span>
            {decisionText && (
              <span className="rounded-full bg-paper px-2 py-0.5 text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
                {decisionText}
              </span>
            )}
            {pr.mergeable === "CONFLICTING" && (
              <span className="rounded-full bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink">
                Conflicts
              </span>
            )}
            <div className="ml-auto flex items-center gap-2">
              {pr.url && (
                <a
                  href={pr.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-faint text-ink-2 underline-offset-2 transition-colors hover:text-ink hover:underline"
                >
                  <span>GitHub</span>
                  <Icon name="out" size="xs" />
                </a>
              )}
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label="Refresh pull request"
                title="Refresh"
                disabled={statusQuery.isFetching}
                onClick={() => void statusQuery.refetch()}
              >
                <Icon name="reload" size="xs" />
              </Button>
            </div>
          </div>

          <h2 className="m-0 text-body font-medium text-ink">{pr.title}</h2>
          <p className="m-0 truncate font-mono text-faint text-ink-3">
            {pr.head_branch} -&gt; {pr.base_branch}
          </p>

          {(pr.state === "open" || pr.state === "draft") && (
            <div className="flex flex-wrap items-center gap-1.5 border-t border-hair-2 pt-2.5">
              <Select
                size="sm"
                aria-label="Merge method"
                value={mergeMethod}
                disabled={mergeMutation.isPending || !canMerge}
                onChange={(event) => {
                  setMergeMethod(parseMergeMethod(event.target.value));
                  setArmingMerge(false);
                }}
              >
                <option value="squash">Squash &amp; merge</option>
                <option value="merge">Merge commit</option>
                <option value="rebase">Rebase &amp; merge</option>
              </Select>
              {armingMerge ? (
                <>
                  <Button
                    type="button"
                    size="sm"
                    variant="primary"
                    disabled={mergeMutation.isPending || !canMerge}
                    onClick={() => void confirmMerge()}
                  >
                    Confirm {mergeMethodLabel(mergeMethod).toLowerCase()}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    disabled={mergeMutation.isPending}
                    onClick={() => setArmingMerge(false)}
                  >
                    Cancel
                  </Button>
                </>
              ) : (
                <Button
                  type="button"
                  size="sm"
                  variant={failingChecks.length === 0 && canMerge ? "primary" : "quiet"}
                  disabled={mergeMutation.isPending || !canMerge}
                  title={
                    pr.is_draft
                      ? "Mark the draft ready for review before merging."
                      : pr.mergeable === "CONFLICTING"
                        ? "Resolve merge conflicts before merging."
                        : mergeMethodLabel(mergeMethod)
                  }
                  onClick={() => setArmingMerge(true)}
                >
                  <Icon name="layers" size="xs" />
                  {mergeMethodLabel(mergeMethod)}
                </Button>
              )}
            </div>
          )}
        </section>

        <section aria-label="CI checks" className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-meta font-medium text-ink">CI checks · {checks.length}</span>
            {checks.length > 0 && (
              <span className="text-faint text-ink-3">
                {[
                  passedCount > 0 ? `${passedCount} passed` : null,
                  failingChecks.length > 0 ? `${failingChecks.length} failed` : null,
                  pendingCount > 0 ? `${pendingCount} pending` : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            )}
            {failingChecks.length > 0 && (
              <Button
                type="button"
                size="sm"
                variant="primary"
                className="ml-auto"
                onClick={() => handOffToAgent(buildFixFailingCiPrompt(pr, failingChecks), "CI fix")}
              >
                <Icon name="spark" size="xs" />
                Fix failing CI
              </Button>
            )}
          </div>

          {checks.length === 0 ? (
            <p className="m-0 rounded-paper border border-hair bg-paper-2 px-3 py-2.5 text-meta text-ink-3">
              No CI checks reported yet.
            </p>
          ) : (
            <ul
              aria-label="CI checks"
              className="m-0 flex list-none flex-col divide-y divide-hair-2 rounded-paper border border-hair bg-paper-2 p-0"
            >
              {checks.map((check) => {
                const key = `${check.name}:${check.run_id ?? check.details_url ?? ""}`;
                const logOpen = !!expandedLogs[key];
                return (
                  <li key={key} data-pr-check={check.bucket} className="flex flex-col">
                    <div className="flex min-w-0 items-center gap-2 px-3 py-2 text-meta">
                      <CheckIcon bucket={check.bucket} />
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium text-ink">{check.name}</div>
                        {check.workflow && (
                          <div className="truncate text-faint text-ink-3">{check.workflow}</div>
                        )}
                      </div>
                      <span
                        className={cn(
                          "flex-none rounded-full px-2 py-0.5 text-faint",
                          check.bucket === "fail"
                            ? "bg-ink font-medium text-paper-2"
                            : "bg-paper text-ink-3",
                        )}
                      >
                        {checkBucketLabel(check)}
                      </span>
                      {check.failed_log && (
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          aria-expanded={logOpen}
                          onClick={() =>
                            setExpandedLogs((prev) => ({ ...prev, [key]: !prev[key] }))
                          }
                        >
                          {logOpen ? "Hide log" : "Show log"}
                        </Button>
                      )}
                      {check.details_url && (
                        <a
                          href={check.details_url}
                          target="_blank"
                          rel="noreferrer"
                          aria-label={`Open ${check.name} details`}
                          className="inline-flex flex-none items-center text-ink-3 transition-colors hover:text-ink"
                        >
                          <Icon name="out" size="xs" />
                        </a>
                      )}
                    </div>
                    {check.failed_log && logOpen && (
                      <pre
                        aria-label={`Failed log for ${check.name}`}
                        className="m-0 max-h-[220px] overflow-auto border-t border-hair-2 bg-paper px-3 py-2 font-mono text-faint text-ink-2 whitespace-pre-wrap"
                      >
                        {check.failed_log}
                      </pre>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section aria-label="Review threads" className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <span className="text-meta font-medium text-ink">
              Review threads · {threads.length}
            </span>
            {threads.length > 0 && (
              <span className="text-faint text-ink-3">{unresolvedThreads.length} open</span>
            )}
          </div>

          {sortedThreads.length === 0 ? (
            <p className="m-0 rounded-paper border border-hair bg-paper-2 px-3 py-2.5 text-meta text-ink-3">
              No review threads on this pull request.
            </p>
          ) : (
            <ul aria-label="Review threads" className="m-0 flex list-none flex-col gap-2.5 p-0">
              {sortedThreads.map((thread) => (
                <ReviewThreadCard
                  key={thread.id}
                  pr={pr}
                  thread={thread}
                  busy={replyMutation.isPending || resolveMutation.isPending}
                  onAddress={() =>
                    handOffToAgent(buildAddressThreadPrompt(pr, thread), "Review thread")
                  }
                  onToggleResolve={async () => {
                    const nextResolved = !thread.is_resolved;
                    const res = await attempt(
                      resolveMutation.mutateAsync({
                        session_id: sessionId,
                        thread_id: thread.id,
                        resolved: nextResolved,
                      }),
                    );
                    if (!res.ok) {
                      toast(errorWords(res.error, "Atlas couldn't update that review thread."));
                      return;
                    }
                    const done = res.value;
                    if ("ok" in done && !done.ok) {
                      toast(done.summary || "Couldn't update that review thread.");
                      return;
                    }
                    toast(
                      ("summary" in done && done.summary) ||
                        (nextResolved ? "Resolved review thread." : "Reopened review thread."),
                    );
                    void statusQuery.refetch();
                  }}
                  onReply={async (body, resolve) => {
                    const res = await attempt(
                      replyMutation.mutateAsync({
                        session_id: sessionId,
                        thread_id: thread.id,
                        body,
                        resolve,
                      }),
                    );
                    if (!res.ok) {
                      toast(errorWords(res.error, "Atlas couldn't post that reply."));
                      return false;
                    }
                    const done = res.value;
                    if ("ok" in done && !done.ok) {
                      toast(done.summary || "Couldn't post that reply.");
                      return false;
                    }
                    toast(("summary" in done && done.summary) || "Posted reply.");
                    void statusQuery.refetch();
                    return true;
                  }}
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

function CheckIcon({ bucket }: { bucket: CodePrCheckRun["bucket"] }) {
  if (bucket === "pass") return <Icon name="check" size="xs" className="flex-none text-ink" />;
  if (bucket === "fail") return <Icon name="alert" size="xs" className="flex-none text-ink" />;
  if (bucket === "pending") return <Icon name="clock" size="xs" className="flex-none text-ink-3" />;
  return <Icon name="minus" size="xs" className="flex-none text-ink-4" />;
}

function ReviewThreadCard({
  pr,
  thread,
  busy,
  onAddress,
  onToggleResolve,
  onReply,
}: {
  pr: CodePrInfo;
  thread: CodePrReviewThread;
  busy: boolean;
  onAddress: () => void;
  onToggleResolve: () => Promise<void>;
  onReply: (body: string, resolve: boolean) => Promise<boolean>;
}) {
  const [replyText, setReplyText] = useState("");
  const location = thread.line
    ? `${thread.path}:${thread.line}`
    : thread.path || `PR #${pr.number}`;

  const submit = async (resolve: boolean) => {
    const trimmed = replyText.trim();
    if (!trimmed) return;
    if (await onReply(trimmed, resolve)) setReplyText("");
  };

  return (
    <li
      data-pr-thread={thread.id}
      className={cn(
        "flex flex-col gap-2 rounded-paper border border-hair bg-paper-2 p-3",
        thread.is_resolved && "opacity-75",
      )}
    >
      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
        <span className="min-w-0 flex-1 truncate font-mono text-faint font-medium text-ink">
          {location}
        </span>
        {thread.is_resolved && (
          <span className="rounded-full bg-paper-3 px-2 py-0.5 text-faint text-ink-3">
            Resolved
          </span>
        )}
        {thread.is_outdated && (
          <span className="rounded-full bg-paper px-2 py-0.5 text-faint text-ink-3">Outdated</span>
        )}
        <Button type="button" size="sm" variant="quiet" onClick={onAddress}>
          <Icon name="chat" size="xs" />
          Address in chat
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          disabled={busy}
          onClick={() => void onToggleResolve()}
        >
          {thread.is_resolved ? "Reopen" : "Resolve"}
        </Button>
      </div>

      <div className="flex flex-col gap-2">
        {(thread.comments ?? []).map((comment) => (
          <div key={comment.id} className="flex flex-col gap-0.5 text-meta">
            <div className="flex items-center gap-2 text-faint text-ink-3">
              <span className="font-medium text-ink-2">@{comment.author}</span>
              {comment.url && (
                <a
                  href={comment.url}
                  target="_blank"
                  rel="noreferrer"
                  className="ml-auto text-ink-3 hover:text-ink"
                >
                  View
                </a>
              )}
            </div>
            <p className="m-0 whitespace-pre-wrap text-meta text-ink-2">{comment.body}</p>
          </div>
        ))}
      </div>

      <form
        aria-label={`Reply to ${location}`}
        className="flex items-center gap-1.5 border-t border-hair-2 pt-2"
        onSubmit={(event) => {
          event.preventDefault();
          void submit(false);
        }}
      >
        <input
          type="text"
          aria-label={`Reply to ${location}`}
          placeholder="Reply to thread"
          value={replyText}
          disabled={busy}
          onChange={(event) => setReplyText(event.target.value)}
          className={`${FIELD_LOOK} h-[28px] min-w-0 flex-1 px-2.5 text-meta`}
        />
        <Button type="submit" size="sm" variant="quiet" disabled={busy || !replyText.trim()}>
          Reply
        </Button>
        {!thread.is_resolved && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={busy || !replyText.trim()}
            onClick={() => void submit(true)}
          >
            Reply &amp; resolve
          </Button>
        )}
      </form>
    </li>
  );
}

function CreatePrView({
  sessionId,
  branch,
  defaultBaseBranch,
  busy,
  refreshing,
  onRefresh,
  onCreate,
}: {
  sessionId: string;
  branch: string | null;
  defaultBaseBranch: string;
  busy: boolean;
  refreshing: boolean;
  onRefresh: () => void;
  onCreate: (fields: {
    title: string;
    baseBranch: string;
    body: string;
    draft: boolean;
  }) => Promise<boolean>;
}) {
  const bodyId = useId();
  const [prevSession, setPrevSession] = useState(sessionId);
  const [title, setTitle] = useState("");
  const [baseBranch, setBaseBranch] = useState(defaultBaseBranch);
  const [body, setBody] = useState("");
  const [draft, setDraft] = useState(false);

  if (prevSession !== sessionId) {
    setPrevSession(sessionId);
    setTitle("");
    setBaseBranch(defaultBaseBranch);
    setBody("");
    setDraft(false);
  }

  const submit = async () => {
    const cleanTitle = title.trim();
    if (!cleanTitle) return;
    const created = await onCreate({
      title: cleanTitle,
      baseBranch: baseBranch.trim(),
      body: body.trim(),
      draft,
    });
    if (created) {
      setTitle("");
      setBody("");
    }
  };

  return (
    <div data-code-pr-create="" className="flex min-h-0 flex-1 flex-col overflow-y-auto p-3.5">
      <form
        aria-label="Create pull request"
        className="flex flex-col gap-3 rounded-paper border border-hair bg-paper-2 p-4"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <div className="flex items-center gap-2">
          <div className="min-w-0 flex-1">
            <h2 className="m-0 text-body font-medium text-ink">Open pull request</h2>
            {branch && (
              <p className="m-0 truncate font-mono text-faint text-ink-3">
                {branch} -&gt; {baseBranch || defaultBaseBranch}
              </p>
            )}
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Refresh pull request"
            title="Refresh"
            disabled={refreshing}
            onClick={onRefresh}
          >
            <Icon name="reload" size="xs" />
          </Button>
        </div>

        <label className={FIELD_GROUP}>
          <span>Title</span>
          <input
            type="text"
            aria-label="PR title"
            placeholder="Short summary of this change"
            value={title}
            disabled={busy}
            onChange={(event) => setTitle(event.target.value)}
            className={`${FIELD_LOOK} h-9 w-full px-3 text-body`}
          />
        </label>

        <label className={FIELD_GROUP}>
          <span>Base branch</span>
          <input
            type="text"
            aria-label="Base branch"
            placeholder="main"
            value={baseBranch}
            disabled={busy}
            onChange={(event) => setBaseBranch(event.target.value)}
            className={`${FIELD_LOOK} h-9 w-full px-3 font-mono text-meta`}
          />
        </label>

        <label htmlFor={bodyId} className={FIELD_GROUP}>
          <span>Body</span>
          <Textarea
            id={bodyId}
            aria-label="PR body"
            size="lines"
            rows={5}
            placeholder="What changed and how it was verified"
            value={body}
            disabled={busy}
            onChange={(event) => setBody(event.target.value)}
          />
        </label>

        <div className="flex items-center justify-between gap-2 pt-1">
          <div className="flex items-center gap-2.5">
            <Switch
              on={draft}
              onFlip={() => setDraft((prev) => !prev)}
              label="Draft PR"
              disabled={busy}
            />
            <span className={FIELD_LABEL}>Draft PR</span>
          </div>
          <Button type="submit" size="sm" variant="primary" disabled={busy || !title.trim()}>
            Create PR
          </Button>
        </div>
      </form>
    </div>
  );
}
