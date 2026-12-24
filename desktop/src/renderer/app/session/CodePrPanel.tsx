// Calm PR & CI finish-line panel for Atlas Code: create PR when none exists, inspect PR metadata,
// CI check runs with expandable failing logs, GraphQL review threads with inline reply & resolve,
// merge control, and 1-click handoff to the active agent composer.
import { useStore } from "@nanostores/react";
import { useId, useState } from "react";
import type {
  CodePrCheckBucket,
  CodePrInfo,
  CodePrMergeMethod,
  CodePrReviewThread,
  CodePrState,
} from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { FIELD_GROUP, FIELD_LABEL, FIELD_LOOK } from "../../components/ui/field";
import { Select } from "../../components/ui/select";
import { Switch } from "../../components/ui/switch";
import { Textarea } from "../../components/ui/textarea";
import { cn } from "../../lib/utils";
import { useBoxHandles } from "./box-handle";
import { useChatStores } from "./chat-context";
import { CodePrWatcherToggle } from "./CodePrWatcherToggle";
import {
  buildAddressThreadPrompt,
  buildFixFailingCiPrompt,
  runPrOp,
  useCodePrMutations,
  useCodePrStatus,
} from "./CodeWorkspaceActions";

const errorWords = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback;

const PR_STATE_LABEL: Record<CodePrState, string> = {
  open: "Open",
  draft: "Draft",
  merged: "Merged",
  closed: "Closed",
};
const CHECK_LABEL: Record<CodePrCheckBucket, string> = {
  pass: "Passed",
  fail: "Failed",
  pending: "Pending",
  neutral: "Skipped",
};
const MERGE_LABEL: Record<CodePrMergeMethod, string> = {
  squash: "Squash & merge",
  merge: "Merge commit",
  rebase: "Rebase & merge",
};
const REVIEW_LABEL: Readonly<Record<string, string>> = {
  APPROVED: "Approved",
  CHANGES_REQUESTED: "Changes requested",
  REVIEW_REQUIRED: "Review required",
};
const UNAVAILABLE_TITLE: Readonly<Record<string, string>> = {
  gh_missing: "GitHub CLI isn't installed",
  gh_auth_required: "Sign in to GitHub CLI",
  not_git_repo: "No git branch active",
};

const parseMergeMethod = (value: string): CodePrMergeMethod =>
  value === "merge" || value === "rebase" ? value : "squash";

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
  const mutations = useCodePrMutations(sessionId);
  const [expandedLogs, setExpandedLogs] = useState<Readonly<Record<string, boolean>>>({});
  const [mergeMethod, setMergeMethod] = useState<CodePrMergeMethod>("squash");
  const [armingMerge, setArmingMerge] = useState(false);

  const refetch = () => {
    void statusQuery.refetch();
  };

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
          <Button type="button" variant="quiet" size="sm" onClick={refetch}>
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
        branch={data.branch || null}
        defaultBaseBranch={data.default_base_branch || "main"}
        busy={mutations.create.isPending}
        refreshing={statusQuery.isFetching}
        onRefresh={refetch}
        onCreate={(fields) =>
          runPrOp(
            () =>
              mutations.create.mutateAsync({
                session_id: sessionId,
                title: fields.title,
                body: fields.body,
                base_branch: fields.baseBranch || null,
                draft: fields.draft,
              }),
            "Atlas couldn't create the pull request.",
            "Created pull request.",
            refetch,
          )
        }
      />
    );
  }

  if (data.status !== "ok" || !data.pr) {
    return (
      <div data-code-pr-unavailable="" className="flex flex-1 flex-col gap-3 p-3.5">
        <div className="flex flex-col gap-2 rounded-paper border border-hair bg-paper-2 p-4">
          <div className="flex items-center gap-2 text-body font-medium text-ink">
            <Icon name="info" size="s" className="text-ink-3" />
            <span>{UNAVAILABLE_TITLE[data.status] ?? "Pull request status unavailable"}</span>
          </div>
          {data.detail && <p className="m-0 text-meta text-ink-3">{data.detail}</p>}
          <div className="pt-1">
            <Button
              type="button"
              variant="quiet"
              size="sm"
              disabled={statusQuery.isFetching}
              onClick={refetch}
            >
              <Icon name="reload" size="xs" />
              Refresh
            </Button>
          </div>
        </div>
      </div>
    );
  }

  const { pr, checks, threads } = data;
  const failingChecks = checks.filter((check) => check.state === "fail");
  const passedCount = checks.filter((check) => check.state === "pass").length;
  const pendingCount = checks.filter((check) => check.state === "pending").length;
  const unresolvedCount = threads.filter((thread) => !thread.is_resolved).length;
  const sortedThreads = [...threads].sort((a, b) => Number(a.is_resolved) - Number(b.is_resolved));
  const decisionText = pr.review_decision ? (REVIEW_LABEL[pr.review_decision] ?? null) : null;
  const canMerge = pr.state === "open" && pr.mergeable !== "CONFLICTING";
  const checkCounts = [
    passedCount > 0 ? `${passedCount} passed` : null,
    failingChecks.length > 0 ? `${failingChecks.length} failed` : null,
    pendingCount > 0 ? `${pendingCount} pending` : null,
  ]
    .filter(Boolean)
    .join(" · ");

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
              {PR_STATE_LABEL[pr.state]}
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
              <CodePrWatcherToggle sessionId={sessionId} prStatus={data} />
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label="Refresh pull request"
                title="Refresh"
                disabled={statusQuery.isFetching}
                onClick={refetch}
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
                disabled={mutations.merge.isPending || !canMerge}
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
                    disabled={mutations.merge.isPending || !canMerge}
                    onClick={() => {
                      setArmingMerge(false);
                      void runPrOp(
                        () =>
                          mutations.merge.mutateAsync({
                            session_id: sessionId,
                            method: mergeMethod,
                          }),
                        "Atlas couldn't merge the pull request.",
                        "Merged pull request.",
                        refetch,
                      );
                    }}
                  >
                    Confirm {MERGE_LABEL[mergeMethod].toLowerCase()}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    disabled={mutations.merge.isPending}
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
                  disabled={mutations.merge.isPending || !canMerge}
                  title={
                    pr.is_draft
                      ? "Mark the draft ready for review before merging."
                      : pr.mergeable === "CONFLICTING"
                        ? "Resolve merge conflicts before merging."
                        : MERGE_LABEL[mergeMethod]
                  }
                  onClick={() => setArmingMerge(true)}
                >
                  <Icon name="layers" size="xs" />
                  {MERGE_LABEL[mergeMethod]}
                </Button>
              )}
            </div>
          )}
        </section>

        <section aria-label="CI checks" className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-meta font-medium text-ink">CI checks · {checks.length}</span>
            {checkCounts && <span className="text-faint text-ink-3">{checkCounts}</span>}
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
                const key = `${check.name}:${check.details_url ?? ""}`;
                const logOpen = !!expandedLogs[key];
                return (
                  <li key={key} data-pr-check={check.state} className="flex flex-col">
                    <div className="flex min-w-0 items-center gap-2 px-3 py-2 text-meta">
                      <CheckIcon state={check.state} />
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium text-ink">{check.name}</div>
                        {check.workflow && (
                          <div className="truncate text-faint text-ink-3">{check.workflow}</div>
                        )}
                      </div>
                      <span
                        className={cn(
                          "flex-none rounded-full px-2 py-0.5 text-faint",
                          check.state === "fail"
                            ? "bg-ink font-medium text-paper-2"
                            : "bg-paper text-ink-3",
                        )}
                      >
                        {CHECK_LABEL[check.state]}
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
                        className="m-0 max-h-[220px] overflow-auto border-t border-hair-2 bg-paper px-3 py-2 font-mono text-faint whitespace-pre-wrap text-ink-2"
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
              <span className="text-faint text-ink-3">{unresolvedCount} open</span>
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
                  busy={mutations.reply.isPending || mutations.resolve.isPending}
                  onAddress={() =>
                    handOffToAgent(buildAddressThreadPrompt(pr, thread), "Review thread")
                  }
                  onToggleResolve={() =>
                    runPrOp(
                      () =>
                        mutations.resolve.mutateAsync({
                          session_id: sessionId,
                          thread_id: thread.id,
                          resolved: !thread.is_resolved,
                        }),
                      "Atlas couldn't update that review thread.",
                      thread.is_resolved ? "Reopened review thread." : "Resolved review thread.",
                      refetch,
                    )
                  }
                  onReply={(body, resolve) =>
                    runPrOp(
                      () =>
                        mutations.reply.mutateAsync({
                          session_id: sessionId,
                          thread_id: thread.id,
                          body,
                          resolve,
                        }),
                      "Atlas couldn't post that reply.",
                      "Posted reply.",
                      refetch,
                    )
                  }
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

const CHECK_ICON = {
  pass: ["check", "text-ink"],
  fail: ["alert", "text-ink"],
  pending: ["clock", "text-ink-3"],
  neutral: ["minus", "text-ink-4"],
} as const;

function CheckIcon({ state }: { state: CodePrCheckBucket }) {
  const [name, tone] = CHECK_ICON[state];
  return <Icon name={name} size="xs" className={cn("flex-none", tone)} />;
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
  onToggleResolve: () => Promise<boolean>;
  onReply: (body: string, resolve: boolean) => Promise<boolean>;
}) {
  const [replyText, setReplyText] = useState("");
  const location = thread.line
    ? `${thread.path}:${thread.line}`
    : thread.path || `PR #${pr.number}`;

  const submit = async (resolve: boolean) => {
    const trimmed = replyText.trim();
    if (trimmed && (await onReply(trimmed, resolve))) setReplyText("");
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
            <p className="m-0 text-meta whitespace-pre-wrap text-ink-2">{comment.body}</p>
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
  const [draftForm, setDraftForm] = useState({
    title: "",
    baseBranch: defaultBaseBranch,
    body: "",
    draft: false,
  });

  if (prevSession !== sessionId) {
    setPrevSession(sessionId);
    setDraftForm({ title: "", baseBranch: defaultBaseBranch, body: "", draft: false });
  }

  const submit = async () => {
    const cleanTitle = draftForm.title.trim();
    if (!cleanTitle) return;
    const ok = await onCreate({
      title: cleanTitle,
      baseBranch: draftForm.baseBranch.trim(),
      body: draftForm.body.trim(),
      draft: draftForm.draft,
    });
    if (ok) setDraftForm((prev) => ({ ...prev, title: "", body: "" }));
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
                {branch} -&gt; {draftForm.baseBranch || defaultBaseBranch}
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
            value={draftForm.title}
            disabled={busy}
            onChange={(event) => setDraftForm((p) => ({ ...p, title: event.target.value }))}
            className={`${FIELD_LOOK} h-9 w-full px-3 text-body`}
          />
        </label>

        <label className={FIELD_GROUP}>
          <span>Base branch</span>
          <input
            type="text"
            aria-label="Base branch"
            placeholder="main"
            value={draftForm.baseBranch}
            disabled={busy}
            onChange={(event) => setDraftForm((p) => ({ ...p, baseBranch: event.target.value }))}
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
            value={draftForm.body}
            disabled={busy}
            onChange={(event) => setDraftForm((p) => ({ ...p, body: event.target.value }))}
          />
        </label>

        <div className="flex items-center justify-between gap-2 pt-1">
          <div className="flex items-center gap-2.5">
            <Switch
              on={draftForm.draft}
              onFlip={() => setDraftForm((p) => ({ ...p, draft: !p.draft }))}
              label="Draft PR"
              disabled={busy}
            />
            <span className={FIELD_LABEL}>Draft PR</span>
          </div>
          <Button
            type="submit"
            size="sm"
            variant="primary"
            disabled={busy || !draftForm.title.trim()}
          >
            Create PR
          </Button>
        </div>
      </form>
    </div>
  );
}
