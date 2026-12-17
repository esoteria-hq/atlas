// Changed files and interactive unified diff review for a coding job inside `CodingJobView`.
import { type FormEvent, useState } from "react";
import type { CodingJobGitActionKind } from "../../../contract/generated";
import { AlreadyDone } from "../../api";
import { useCodingDirectActions, useCodingJobDiff, useKeepCodingJob } from "../../api/coding-jobs";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button, buttonVariants } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";

interface DiffLine {
  id: string;
  kind: "meta" | "hunk" | "add" | "remove" | "context";
  text: string;
  oldLine: number | null;
  newLine: number | null;
  filePath: string;
}

interface DiffFileSection {
  path: string;
  lines: DiffLine[];
}

interface CommentTarget {
  lineId: string;
  path: string;
  lineNumber: number;
}

const HUNK_RE = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/;
const DIFF_GIT_RE = /^diff --git a\/(.+?) b\/(.+)$/;

function parseUnifiedDiff(patch: string, fallbackPath: string): DiffFileSection[] {
  if (!patch.trim()) return [];
  const rawLines = patch.replace(/\r\n/g, "\n").split("\n");
  const sections: DiffFileSection[] = [];
  let current: DiffFileSection | null = null;
  let oldLine = 0;
  let newLine = 0;
  let inHunk = false;

  const ensureSection = (path: string) => {
    if (!current || current.path !== path) {
      current = { path, lines: [] };
      sections.push(current);
    }
    return current;
  };

  for (let index = 0; index < rawLines.length; index++) {
    const raw = rawLines[index] ?? "";
    if (index === rawLines.length - 1 && raw === "") continue;

    const gitMatch = DIFF_GIT_RE.exec(raw);
    if (gitMatch) {
      const nextPath = gitMatch[2] ?? fallbackPath;
      current = { path: nextPath, lines: [] };
      sections.push(current);
      inHunk = false;
      current.lines.push({
        id: `${sections.length}:${index}`,
        kind: "meta",
        text: raw,
        oldLine: null,
        newLine: null,
        filePath: nextPath,
      });
      continue;
    }

    const section = ensureSection(current?.path ?? fallbackPath);
    if (raw.startsWith("+++ b/")) {
      const nextPath = raw.slice("+++ b/".length).trim();
      if (nextPath && nextPath !== "/dev/null") section.path = nextPath;
      section.lines.push({
        id: `${sections.length}:${index}`,
        kind: "meta",
        text: raw,
        oldLine: null,
        newLine: null,
        filePath: section.path,
      });
      continue;
    }

    if (raw.startsWith("--- ") || raw.startsWith("+++ ") || raw.startsWith("index ")) {
      section.lines.push({
        id: `${sections.length}:${index}`,
        kind: "meta",
        text: raw,
        oldLine: null,
        newLine: null,
        filePath: section.path,
      });
      continue;
    }

    const hunkMatch = HUNK_RE.exec(raw);
    if (hunkMatch) {
      oldLine = Number(hunkMatch[1] ?? 1);
      newLine = Number(hunkMatch[2] ?? 1);
      inHunk = true;
      section.lines.push({
        id: `${sections.length}:${index}`,
        kind: "hunk",
        text: raw,
        oldLine: null,
        newLine: null,
        filePath: section.path,
      });
      continue;
    }

    if (inHunk && raw.startsWith("+")) {
      section.lines.push({
        id: `${sections.length}:${index}`,
        kind: "add",
        text: raw,
        oldLine: null,
        newLine,
        filePath: section.path,
      });
      newLine += 1;
      continue;
    }

    if (inHunk && raw.startsWith("-")) {
      section.lines.push({
        id: `${sections.length}:${index}`,
        kind: "remove",
        text: raw,
        oldLine,
        newLine: null,
        filePath: section.path,
      });
      oldLine += 1;
      continue;
    }

    if (inHunk) {
      section.lines.push({
        id: `${sections.length}:${index}`,
        kind: "context",
        text: raw,
        oldLine,
        newLine,
        filePath: section.path,
      });
      oldLine += 1;
      newLine += 1;
      continue;
    }

    section.lines.push({
      id: `${sections.length}:${index}`,
      kind: "meta",
      text: raw,
      oldLine: null,
      newLine: null,
      filePath: section.path,
    });
  }

  return sections;
}

export function CodingJobDiff({ jobId, revision }: { jobId: string; revision: string }) {
  const engine = useEngine();
  const keep = useKeepCodingJob();
  const { gitAction } = useCodingDirectActions();
  const read = useCodingJobDiff(jobId, true, revision);
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [commentTarget, setCommentTarget] = useState<CommentTarget | null>(null);
  const [commentText, setCommentText] = useState("");
  const [sendingComment, setSendingComment] = useState(false);
  const [commitOpen, setCommitOpen] = useState(false);
  const [commitMessage, setCommitMessage] = useState("");
  const [busyAction, setBusyAction] = useState<CodingJobGitActionKind | null>(null);
  const [prUrl, setPrUrl] = useState<string | null>(null);

  if (read.isError) {
    return (
      <p role="alert" className="m-0 text-meta text-ink-3">
        {read.error instanceof Error
          ? read.error.message
          : "Atlas couldn't read this job's changes."}
      </p>
    );
  }
  if (!read.data) return <Skeleton />;
  const { files = [], patch = "", truncated, unavailable } = read.data;
  if (unavailable) return <p className="m-0 text-meta text-ink-3">{unavailable}</p>;
  if (files.length === 0) {
    return <p className="m-0 text-meta text-ink-3">No tracked file changes yet.</p>;
  }

  const sections = parseUnifiedDiff(patch, files[0]?.path ?? "changes");
  const activeFilter =
    selectedFile && files.some((file) => file.path === selectedFile) ? selectedFile : null;
  const visibleSections = activeFilter
    ? sections.filter((section) => section.path === activeFilter)
    : sections;

  const submitComment = async (event: FormEvent) => {
    event.preventDefault();
    if (!commentTarget || !commentText.trim() || sendingComment) return;
    setSendingComment(true);
    const body = `Review comment on \`${commentTarget.path}:${commentTarget.lineNumber}\`:\n${commentText.trim()}`;
    const res = await attempt(
      engine.once("coding_job.reply", {
        job_id: jobId,
        text: body,
        mode: "steer",
      }),
    );
    setSendingComment(false);
    if (!res.ok) {
      toast(
        res.error instanceof Error ? res.error.message : "Atlas couldn't send that review comment.",
      );
      return;
    }
    if (!(res.value instanceof AlreadyDone)) keep(res.value.card);
    setCommentTarget(null);
    setCommentText("");
    toast("Sent review comment to coding job.");
  };

  const runGitAction = async (action: CodingJobGitActionKind, message?: string) => {
    if (busyAction) return;
    setBusyAction(action);
    const res = await attempt(
      gitAction({
        job_id: jobId,
        action,
        ...(message !== undefined ? { message } : {}),
      }),
    );
    setBusyAction(null);
    if (!res.ok) {
      toast(res.error instanceof Error ? res.error.message : "Action failed.");
      return;
    }
    if (res.value instanceof AlreadyDone) return;
    if (!res.value.ok) {
      toast(res.value.detail || "Action failed.");
      return;
    }
    if (action === "commit") {
      setCommitOpen(false);
      setCommitMessage("");
    }
    if (res.value.pr_url) setPrUrl(res.value.pr_url);
    toast(res.value.detail || "Done.");
  };

  return (
    <div className="flex flex-col gap-3">
      <div
        role="group"
        aria-label="Changed files"
        className="flex flex-col gap-0.5 rounded-inset border border-hair bg-paper p-1.5"
      >
        <button
          data-raw="row"
          type="button"
          aria-pressed={activeFilter === null}
          onClick={() => setSelectedFile(null)}
          className={cn(
            "flex w-full items-center justify-between gap-2 rounded-[6px] px-2 py-1 text-left text-meta transition-colors",
            activeFilter === null
              ? "bg-paper-2 font-medium text-ink shadow-(--shadow-sheet)"
              : "text-ink-2 hover:bg-paper-2 hover:text-ink",
          )}
        >
          <span>All files</span>
          <span className="tabular-nums text-faint text-ink-3">{files.length}</span>
        </button>
        {files.map((file) => {
          const active = activeFilter === file.path;
          return (
            <button
              key={file.path}
              data-raw="row"
              type="button"
              aria-pressed={active}
              onClick={() => setSelectedFile(file.path)}
              className={cn(
                "flex w-full min-w-0 items-center justify-between gap-2 rounded-[6px] px-2 py-1 text-left text-meta transition-colors",
                active
                  ? "bg-paper-2 font-medium text-ink shadow-(--shadow-sheet)"
                  : "text-ink-2 hover:bg-paper-2 hover:text-ink",
              )}
            >
              <span className="min-w-0 truncate font-mono text-faint text-ink">{file.path}</span>
              <span className="flex-none tabular-nums text-faint">
                {file.binary ? (
                  <span className="text-ink-3">binary</span>
                ) : (
                  <>
                    {(file.added ?? 0) > 0 && <span className="text-done">+{file.added} </span>}
                    {(file.removed ?? 0) > 0 && <span className="text-ink">−{file.removed}</span>}
                  </>
                )}
              </span>
            </button>
          );
        })}
      </div>

      {truncated && (
        <p className="m-0 text-faint text-ink-3">
          Diff output was shortened to keep this view fast.
        </p>
      )}

      {visibleSections.length > 0 && (
        <div
          aria-label="Unified diff"
          className="flex flex-col gap-2 overflow-x-auto rounded-inset border border-hair bg-paper p-2 font-mono text-faint leading-relaxed"
        >
          {visibleSections.map((section) => (
            <div key={section.path} className="flex flex-col">
              {section.lines.map((line) => {
                const clickable =
                  line.kind === "add" || line.kind === "remove" || line.kind === "context";
                const lineNumber = line.newLine ?? line.oldLine ?? 1;
                const isCommenting = commentTarget?.lineId === line.id;

                if (!clickable) {
                  return (
                    <div
                      key={line.id}
                      className={cn(
                        "px-2 py-0.5 whitespace-pre",
                        line.kind === "hunk" ? "text-ink-3" : "font-medium text-ink-2",
                      )}
                    >
                      {line.text || " "}
                    </div>
                  );
                }

                return (
                  <div key={line.id} className="flex flex-col">
                    <button
                      data-raw="row"
                      type="button"
                      aria-label={
                        line.kind === "remove"
                          ? `Comment on removed ${section.path}:${lineNumber}`
                          : `Comment on ${section.path}:${lineNumber}`
                      }
                      onClick={() => {
                        setCommentTarget({
                          lineId: line.id,
                          path: section.path,
                          lineNumber,
                        });
                        setCommentText("");
                      }}
                      className={cn(
                        "flex w-full items-start gap-2 rounded-[4px] px-2 py-0.5 text-left font-mono text-faint transition-colors",
                        line.kind === "add"
                          ? "bg-paper-3 text-done hover:bg-well"
                          : line.kind === "remove"
                            ? "bg-paper-2 text-ink hover:bg-paper-3"
                            : "text-ink-2 hover:bg-paper-2",
                        isCommenting && "ring-1 ring-ink",
                      )}
                    >
                      <span
                        aria-hidden="true"
                        className="w-8 flex-none text-right tabular-nums text-ink-3 select-none"
                      >
                        {lineNumber}
                      </span>
                      <span className="min-w-0 flex-1 whitespace-pre">{line.text || " "}</span>
                    </button>

                    {isCommenting && (
                      <form
                        onSubmit={(event) => void submitComment(event)}
                        className="my-1.5 flex flex-col gap-2 rounded-inset border border-hair bg-paper-2 p-2.5 font-sans"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-faint font-medium text-ink">
                            Comment on {section.path}:{lineNumber}
                          </span>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon-xs"
                            aria-label="Close review comment"
                            onClick={() => setCommentTarget(null)}
                          >
                            <Icon name="x" size="xs" />
                          </Button>
                        </div>
                        <Textarea
                          aria-label="Review comment"
                          rows={2}
                          placeholder="Ask the agent to change this line…"
                          value={commentText}
                          disabled={sendingComment}
                          onChange={(event) => setCommentText(event.target.value)}
                        />
                        <div className="flex items-center justify-end gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            disabled={sendingComment}
                            onClick={() => setCommentTarget(null)}
                          >
                            Cancel
                          </Button>
                          <Button
                            type="submit"
                            size="sm"
                            variant="primary"
                            disabled={sendingComment || !commentText.trim()}
                          >
                            {sendingComment ? "Sending…" : "Send to agent"}
                          </Button>
                        </div>
                      </form>
                    )}
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      )}

      {commitOpen && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!commitMessage.trim()) return;
            void runGitAction("commit", commitMessage.trim());
          }}
          className="flex flex-col gap-2 rounded-inset border border-hair bg-paper-2 p-3"
        >
          <label htmlFor={`commit-msg-${jobId}`} className="text-faint font-medium text-ink-2">
            Commit message
          </label>
          <input
            id={`commit-msg-${jobId}`}
            type="text"
            aria-label="Commit message"
            placeholder="Describe this change…"
            value={commitMessage}
            disabled={busyAction !== null}
            onChange={(event) => setCommitMessage(event.target.value)}
            className="w-full rounded-inset border border-hair bg-paper px-3 py-1.5 text-meta text-ink outline-none placeholder:text-ink-3 focus:border-ink"
          />
          <div className="flex items-center justify-end gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busyAction !== null}
              onClick={() => setCommitOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              size="sm"
              variant="primary"
              disabled={busyAction !== null || !commitMessage.trim()}
            >
              {busyAction === "commit" ? "Committing…" : "Commit changes"}
            </Button>
          </div>
        </form>
      )}

      <footer
        aria-label="Changes actions"
        className="flex flex-wrap items-center gap-1.5 border-t border-hair-2 pt-2.5"
      >
        <Button
          type="button"
          size="sm"
          variant="quiet"
          disabled={busyAction !== null}
          onClick={() => setCommitOpen((was) => !was)}
        >
          Commit
        </Button>
        <Button
          type="button"
          size="sm"
          variant="quiet"
          disabled={busyAction !== null}
          onClick={() => void runGitAction("open_editor")}
        >
          {busyAction === "open_editor" ? "Opening…" : "Open in Editor"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="primary"
          disabled={busyAction !== null}
          onClick={() => void runGitAction("push_pr")}
        >
          {busyAction === "push_pr" ? "Pushing…" : "Push & PR"}
        </Button>
        {prUrl && (
          <a
            href={prUrl}
            target="_blank"
            rel="noreferrer"
            className={buttonVariants({ variant: "quiet", size: "sm" })}
          >
            View PR
          </a>
        )}
      </footer>
    </div>
  );
}
