// The Code workspace's Diff Drawer: the job's changes file by file, with line numbers and soft
// add/remove tints, a review comment on any line sent to the thread, and Commit / Push & PR.
import { type FormEvent, type ReactNode, useState } from "react";
import type { CodingJobCard, CodingJobGitActionKind } from "../../../contract/generated";
import { AlreadyDone } from "../../api";
import { useCodingDirectActions, useCodingJobDiff } from "../../api/coding-jobs";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button, buttonVariants } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { type DiffFile, type DiffLine, joinChanges, parsePatch, splitPath } from "./diff-parse";

/** Which file the drawer was opened on, and the press that opened it (a second press on the same
 * chip scrolls to it again). */
export interface DiffFocus {
  path: string;
  press: number;
}

interface CommentAt {
  path: string;
  line: number;
  key: string;
  code: string;
}

const scrollToFile = (element: HTMLElement | null) =>
  element?.scrollIntoView?.({ block: "start", behavior: "smooth" });

export function CodeDiffDrawer({
  card,
  revision,
  focus,
  onClose,
  onComment,
}: {
  card: CodingJobCard;
  revision: string;
  focus: DiffFocus | null;
  onClose: () => void;
  /** Sends a review comment into the job's thread; true when it went. */
  onComment: (text: string) => Promise<boolean>;
}) {
  const jobId = card.id;
  const read = useCodingJobDiff(jobId, true, revision);
  const { gitAction } = useCodingDirectActions();
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());
  const [seenFocus, setSeenFocus] = useState<DiffFocus | null>(focus);
  const [commentAt, setCommentAt] = useState<CommentAt | null>(null);
  const [comment, setComment] = useState("");
  const [sendingComment, setSendingComment] = useState(false);
  const [commitOpen, setCommitOpen] = useState(false);
  const [commitMessage, setCommitMessage] = useState("");
  const [busy, setBusy] = useState<CodingJobGitActionKind | null>(null);
  const [prUrl, setPrUrl] = useState<string | null>(null);

  if (focus !== seenFocus) {
    setSeenFocus(focus);
    if (focus && collapsed.has(focus.path)) {
      const next = new Set(collapsed);
      next.delete(focus.path);
      setCollapsed(next);
    }
  }

  const data = read.data;
  const files = data ? joinChanges(data.files ?? [], parsePatch(data.patch ?? "")) : [];
  const added = files.reduce((sum, file) => sum + file.added, 0);
  const removed = files.reduce((sum, file) => sum + file.removed, 0);
  const shownPr = prUrl ?? card.pull_request?.url ?? null;

  const toggle = (path: string) => {
    const next = new Set(collapsed);
    if (next.has(path)) next.delete(path);
    else next.add(path);
    setCollapsed(next);
  };

  const sendComment = async (event: FormEvent) => {
    event.preventDefault();
    const words = comment.trim();
    if (!commentAt || !words || sendingComment) return;
    setSendingComment(true);
    const quoted = commentAt.code.trim() ? `\n> ${commentAt.code.trim()}` : "";
    const went = await onComment(
      `Review comment on \`${commentAt.path}:${commentAt.line}\`:${quoted}\n${words}`,
    );
    setSendingComment(false);
    if (!went) return;
    setCommentAt(null);
    setComment("");
  };

  const runGit = async (action: CodingJobGitActionKind, message?: string) => {
    if (busy) return;
    setBusy(action);
    const res = await attempt(
      gitAction({ job_id: jobId, action, ...(message !== undefined ? { message } : {}) }),
    );
    setBusy(null);
    if (!res.ok) {
      toast(res.error instanceof Error ? res.error.message : "Atlas couldn't do that.");
      return;
    }
    if (res.value instanceof AlreadyDone) return;
    if (!res.value.ok) {
      toast(res.value.detail || "Atlas couldn't do that.");
      return;
    }
    if (action === "commit") {
      setCommitOpen(false);
      setCommitMessage("");
    }
    if (res.value.pr_url) setPrUrl(res.value.pr_url);
    toast(res.value.detail || (action === "commit" ? "Committed." : "Pushed."));
  };

  return (
    <aside aria-label="Changes" className="flex h-full min-h-0 w-full min-w-0 flex-col bg-paper">
      <header className="flex flex-none items-center gap-2 border-b border-hair-2 px-4 py-2.5">
        <h2 className="m-0 min-w-0 flex-1 truncate text-meta font-medium text-ink">
          Changes
          {data && (
            <span className="font-normal text-ink-3">
              {" "}
              · {files.length} {files.length === 1 ? "file" : "files"}
            </span>
          )}
        </h2>
        {files.length > 0 && <Counts added={added} removed={removed} />}
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label="Close changes"
          title="Close"
          onClick={onClose}
        >
          <Icon name="x" size="s" />
        </Button>
      </header>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
        {read.isError ? (
          <p role="alert" className="m-0 p-2 text-meta text-ink-3">
            {read.error instanceof Error
              ? read.error.message
              : "Atlas couldn't read this job's changes."}
          </p>
        ) : !data ? (
          <Skeleton />
        ) : data.unavailable ? (
          <p className="m-0 p-2 text-meta text-ink-3">{data.unavailable}</p>
        ) : files.length === 0 ? (
          <p className="m-0 p-2 text-meta text-ink-3">No file changes yet.</p>
        ) : (
          <>
            {data.truncated && (
              <p className="m-0 px-1 text-faint text-ink-3">
                Some changes were shortened to keep this fast.
              </p>
            )}
            {files.map((file) => (
              <FileCard
                key={file.path}
                file={file}
                open={!collapsed.has(file.path)}
                focused={focus?.path === file.path}
                truncated={data.truncated ?? false}
                onToggle={() => toggle(file.path)}
                commentKey={commentAt?.path === file.path ? commentAt.key : null}
                onLine={(line, key) => {
                  setCommentAt({
                    path: file.path,
                    line: line.newLine ?? line.oldLine ?? 1,
                    key,
                    code: line.text,
                  });
                  setComment("");
                }}
                commentBox={
                  commentAt?.path === file.path ? (
                    <form
                      onSubmit={(event) => void sendComment(event)}
                      aria-label={`Comment on ${commentAt.path}:${commentAt.line}`}
                      className="mx-3 my-2 flex flex-col gap-2 rounded-inset border border-hair bg-paper-2 p-2.5 font-sans shadow-(--shadow-sheet)"
                    >
                      <span className="font-mono text-faint font-medium text-ink">
                        Comment on {commentAt.path}:{commentAt.line}
                      </span>
                      <Textarea
                        aria-label="Review comment"
                        rows={2}
                        autoFocus
                        placeholder="Ask the agent to change this line…"
                        value={comment}
                        disabled={sendingComment}
                        onChange={(event) => setComment(event.target.value)}
                      />
                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          disabled={sendingComment}
                          onClick={() => setCommentAt(null)}
                        >
                          Cancel
                        </Button>
                        <Button
                          type="submit"
                          size="sm"
                          variant="primary"
                          disabled={sendingComment || !comment.trim()}
                        >
                          {sendingComment ? "Sending…" : "Send to thread"}
                        </Button>
                      </div>
                    </form>
                  ) : null
                }
              />
            ))}
          </>
        )}
      </div>

      {commitOpen && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (commitMessage.trim()) void runGit("commit", commitMessage.trim());
          }}
          className="flex flex-none flex-col gap-2 border-t border-hair-2 bg-paper-2 px-4 py-3"
        >
          <label htmlFor={`commit-${jobId}`} className="text-faint font-medium text-ink-2">
            Commit message
          </label>
          <input
            id={`commit-${jobId}`}
            type="text"
            autoFocus
            placeholder="Describe this change…"
            value={commitMessage}
            disabled={busy !== null}
            onChange={(event) => setCommitMessage(event.target.value)}
            className="w-full rounded-inset border border-hair bg-paper px-3 py-1.5 text-meta text-ink outline-none placeholder:text-ink-3 focus:border-ink"
          />
          <div className="flex items-center justify-end gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy !== null}
              onClick={() => setCommitOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={busy !== null || !commitMessage.trim()}
            >
              {busy === "commit" ? "Committing…" : "Commit changes"}
            </Button>
          </div>
        </form>
      )}

      <footer
        role="group"
        aria-label="Change actions"
        className="flex flex-none items-center gap-1.5 border-t border-hair px-4 py-2.5"
      >
        <span
          title={card.branch ?? card.project}
          className="inline-flex min-w-0 flex-1 items-center gap-1.5 truncate font-mono text-faint text-ink-3"
        >
          <Icon name="link" size="xs" className="flex-none" />
          <span className="truncate">{card.branch ?? card.project}</span>
        </span>
        {shownPr && (
          <a
            href={shownPr}
            target="_blank"
            rel="noreferrer"
            className={buttonVariants({ variant: "ghost", size: "sm" })}
          >
            View PR
          </a>
        )}
        <Button
          type="button"
          size="sm"
          variant="quiet"
          aria-expanded={commitOpen}
          disabled={busy !== null}
          onClick={() => setCommitOpen((was) => !was)}
        >
          Commit
        </Button>
        <Button
          type="button"
          size="sm"
          variant="primary"
          disabled={busy !== null}
          onClick={() => void runGit("push_pr")}
        >
          {busy === "push_pr" ? "Pushing…" : "Push & PR"}
        </Button>
      </footer>
    </aside>
  );
}

function Counts({ added, removed }: { added: number; removed: number }) {
  return (
    <span className="flex flex-none items-center gap-1.5 font-mono text-faint tabular-nums">
      <span className="text-ink">+{added}</span>
      <span className="text-ink-3">−{removed}</span>
    </span>
  );
}

function FileCard({
  file,
  open,
  focused,
  truncated,
  onToggle,
  commentKey,
  onLine,
  commentBox,
}: {
  file: DiffFile;
  open: boolean;
  focused: boolean;
  truncated: boolean;
  onToggle: () => void;
  commentKey: string | null;
  onLine: (line: DiffLine, key: string) => void;
  commentBox: ReactNode;
}) {
  const { dir, name } = splitPath(file.path);
  return (
    <section
      ref={focused ? scrollToFile : undefined}
      aria-label={file.path}
      className={cn(
        "flex flex-none scroll-mt-3 flex-col overflow-hidden rounded-paper border bg-paper-2",
        focused ? "border-ink-4 shadow-(--shadow-raise)" : "border-hair shadow-(--shadow-sheet)",
      )}
    >
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex w-full min-w-0 items-center gap-2 px-3 py-2 text-left transition-colors hover:bg-paper-3"
      >
        <Icon name={open ? "down" : "right"} size="xs" className="flex-none text-ink-3" />
        <span className="min-w-0 flex-1 truncate font-mono text-faint">
          <span className="text-ink-3">{dir}</span>
          <span className="font-medium text-ink">{name}</span>
        </span>
        {file.status !== "modified" && (
          <span className="flex-none rounded-full border border-hair-2 px-1.5 text-label text-ink-3">
            {file.status === "added" ? "New" : file.status === "deleted" ? "Deleted" : "Renamed"}
          </span>
        )}
        {file.binary ? (
          <span className="flex-none text-faint text-ink-3">Binary</span>
        ) : (
          <Counts added={file.added} removed={file.removed} />
        )}
      </button>
      {open && (
        <div className="border-t border-hair-2 bg-paper">
          {file.binary ? (
            <p className="m-0 px-3 py-2.5 text-faint text-ink-3">A binary file: no preview.</p>
          ) : file.hunks.length === 0 ? (
            <p className="m-0 px-3 py-2.5 text-faint text-ink-3">
              {truncated
                ? "This file's lines were left out to keep this fast."
                : "Its lines aren't in the diff Atlas read."}
            </p>
          ) : (
            <div>
              <div className="font-mono text-faint leading-5">
                {file.hunks.map((hunk, hunkAt) => (
                  <div key={hunkAt} className="flex flex-col">
                    <div className="bg-paper-2 px-3 py-0.5 text-label text-ink-3 select-none">
                      ⋯ {hunk.header}
                    </div>
                    {hunk.lines.map((line, lineAt) => {
                      const key = `${hunkAt}:${lineAt}`;
                      return (
                        <div key={key} className="flex flex-col">
                          <LineRow
                            path={file.path}
                            line={line}
                            commenting={commentKey === key}
                            onClick={() => onLine(line, key)}
                          />
                          {commentKey === key && commentBox}
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function LineRow({
  path,
  line,
  commenting,
  onClick,
}: {
  path: string;
  line: DiffLine;
  commenting: boolean;
  onClick: () => void;
}) {
  const number = line.newLine ?? line.oldLine ?? 1;
  return (
    <button
      data-raw="row"
      type="button"
      aria-label={
        line.kind === "del"
          ? `Comment on removed ${path}:${number}`
          : `Comment on ${path}:${number}`
      }
      aria-pressed={commenting}
      onClick={onClick}
      className={cn(
        "group/line flex w-full items-stretch text-left transition-colors",
        line.kind === "add" ? "bg-grow-soft" : line.kind === "del" ? "bg-save-soft" : "",
        "hover:shadow-[inset_2px_0_0_var(--color-ink-3)]",
        commenting && "shadow-[inset_2px_0_0_var(--color-ink)]",
      )}
    >
      <span
        aria-hidden="true"
        className="w-10 flex-none pr-1.5 text-right tabular-nums text-ink-3 select-none"
      >
        {line.oldLine ?? ""}
      </span>
      <span
        aria-hidden="true"
        className="w-10 flex-none pr-1.5 text-right tabular-nums text-ink-3 select-none"
      >
        {line.newLine ?? ""}
      </span>
      <span
        aria-hidden="true"
        className={cn(
          "w-5 flex-none text-center select-none",
          line.kind === "add"
            ? "bg-grow-line text-ink"
            : line.kind === "del"
              ? "bg-save-line text-ink"
              : "text-ink-3",
        )}
      >
        {line.kind === "add" ? "+" : line.kind === "del" ? "−" : " "}
      </span>
      <span className="min-w-0 flex-1 pr-3 whitespace-pre-wrap text-ink [overflow-wrap:anywhere]">
        {line.text || " "}
      </span>
    </button>
  );
}
