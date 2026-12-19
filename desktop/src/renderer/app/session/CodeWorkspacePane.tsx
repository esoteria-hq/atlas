// The side pane's Atlas Code inspector for a coding thread: Changes (git status, a file's or the
// whole tree's unified diff, stage, unstage, revert, review notes and commit), Terminal (each
// shell command Atlas or the user ran in the thread), and Browser (local dev-server preview).
import { useStore } from "@nanostores/react";
import { type Dispatch, type ReactNode, type SetStateAction, useState } from "react";
import type {
  CodeGitActionKind,
  CodeGitActionResult,
  CodeGitFileEntry,
} from "../../../contract/generated";
import {
  useCodeGitAction,
  useCodeGitDiff,
  useCodeGitStatus,
  useCodeRunCommand,
} from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import type { ToolStep, TranscriptMessage } from "../../store/chat";
import type { CodeWorkspaceTab } from "../../store/side-pane";
import { useBoxHandles } from "./box-handle";
import { useChatStores } from "./chat-context";
import { CodeBrowserTab, extractLocalhostUrl } from "./CodeBrowserTab";
import { CommandCard, type ManualRun, manualEntry, stepEntry } from "./CodeCommandCard";
import { type GitActionExtras, PushAndPrBar, UndoTurnControl } from "./CodeWorkspaceActions";

function detectDevServerUrl(steps: readonly ToolStep[], runs: readonly ManualRun[]): string | null {
  let detected: string | null = null;
  for (const step of steps) {
    const out = step.output || (step.detail?.kind === "shell" ? step.detail.output : "") || "";
    detected = extractLocalhostUrl(out) ?? detected;
  }
  for (const entry of runs) detected = extractLocalhostUrl(entry.error ?? entry.output) ?? detected;
  return detected;
}

export function CodeWorkspacePane({
  sessionId,
  initialTab = "changes",
  onTabChange,
  onComment,
  headerStart,
  headerEnd,
}: {
  sessionId: string;
  initialTab?: CodeWorkspaceTab;
  onTabChange?: (tab: CodeWorkspaceTab) => void;
  /** Takes a review note the user wrote on the diff; else it goes into the chat's box. */
  onComment?: (text: string) => void;
  headerStart?: ReactNode;
  headerEnd?: ReactNode;
}) {
  const [tab, setTab] = useState<CodeWorkspaceTab>(initialTab);
  const [asked, setAsked] = useState(initialTab);
  const [prevSession, setPrevSession] = useState(sessionId);
  const [runs, setRuns] = useState<ManualRun[]>([]);
  const [activeUrl, setActiveUrl] = useState<string | null>(null);
  // Opened again on another tab (Changes, Terminal, or Browser): that tab shows.
  if (asked !== initialTab) {
    setAsked(initialTab);
    setTab(initialTab);
  }
  if (prevSession !== sessionId) {
    setPrevSession(sessionId);
    setRuns([]);
    setActiveUrl(null);
  }
  const status = useCodeGitStatus(sessionId);
  const changed = status.data?.files?.length ?? 0;
  const chat = useStore(useChatStores().chat.$chat);
  const steps = chat.sessionId === sessionId ? shellSteps(chat.messages) : [];
  const detectedUrl = detectDevServerUrl(steps, runs);
  const previewUrl = activeUrl ?? detectedUrl;

  const selectTab = (next: CodeWorkspaceTab) => {
    setTab(next);
    onTabChange?.(next);
  };

  const openBrowser = (url: string) => {
    setActiveUrl(url);
    selectTab("browser");
  };

  return (
    <div data-code-workspace="" className="flex min-h-0 flex-1 flex-col bg-paper">
      <header className="flex h-12 flex-none items-center gap-1.5 border-b border-hair bg-paper pr-2.5 pl-4">
        {headerStart}
        <div
          role="tablist"
          aria-label="Code workspace"
          className="inline-flex h-full min-w-0 items-stretch gap-4"
        >
          <PaneTab selected={tab === "changes"} onSelect={() => selectTab("changes")}>
            <span>Changes</span>
            {changed > 0 && (
              <span
                data-tab-count=""
                className="rounded-full bg-paper-2 px-1.5 py-0.5 text-[10px] leading-none text-ink-3 tabular-nums"
              >
                {changed}
              </span>
            )}
          </PaneTab>
          <PaneTab selected={tab === "terminal"} onSelect={() => selectTab("terminal")}>
            <span>Terminal</span>
          </PaneTab>
          <PaneTab selected={tab === "browser"} onSelect={() => selectTab("browser")}>
            <span>Browser</span>
            {previewUrl && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-done" />}
          </PaneTab>
        </div>
        {headerEnd && <div className="ml-auto flex flex-none items-center gap-1">{headerEnd}</div>}
      </header>
      {tab === "changes" ? (
        <ChangesTab sessionId={sessionId} onComment={onComment} />
      ) : tab === "terminal" ? (
        <TerminalTab
          sessionId={sessionId}
          steps={steps}
          runs={runs}
          setRuns={setRuns}
          detectedUrl={detectedUrl}
          onOpenBrowser={openBrowser}
        />
      ) : (
        <CodeBrowserTab
          sessionId={sessionId}
          detectedUrl={detectedUrl}
          activeUrl={activeUrl}
          onNavigate={setActiveUrl}
        />
      )}
    </div>
  );
}

function PaneTab({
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
        "relative inline-flex min-w-0 items-center gap-1.5 px-0.5 text-meta font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-grow-line",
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

const errorWords = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback;

/** Who wants a file staged, unstaged or reverted: the change it has where. */
const canStage = (file: CodeGitFileEntry) => !!(file.unstaged || file.untracked);
const canUnstage = (file: CodeGitFileEntry) => !!file.staged;
const canRevert = (file: CodeGitFileEntry) => !!file.unstaged && !file.untracked;

/** Returns the filename at the end of a relative repo path. */
function fileBasename(path: string): string {
  const parts = path.split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) ?? path;
}

/** Token color for a git status badge. */
function statusTone(status: string): string {
  if (status === "M") return "text-ink";
  if (status === "A" || status === "??") return "text-done";
  return "text-ink-3";
}

function ChangesTab({
  sessionId,
  onComment,
}: {
  sessionId: string;
  onComment: ((text: string) => void) | undefined;
}) {
  const status = useCodeGitStatus(sessionId);
  const [selected, setSelected] = useState<string | null>(null);
  const [staged, setStaged] = useState(false);
  const diff = useCodeGitDiff(sessionId, { path: selected, staged });
  const action = useCodeGitAction();
  const [message, setMessage] = useState("");
  const [arming, setArming] = useState<string | null>(null);

  const run = async (
    kind: CodeGitActionKind,
    more: GitActionExtras,
  ): Promise<CodeGitActionResult | null> => {
    const res = await attempt(action.mutateAsync({ session_id: sessionId, action: kind, ...more }));
    if (!res.ok) {
      toast(errorWords(res.error, "Atlas couldn't run that git action."));
      return null;
    }
    const done = res.value;
    if (!("summary" in done)) {
      return { ok: true, action: kind, summary: "" };
    }
    if (!done.ok) {
      toast(done.summary || "Git didn't do that.");
      return null;
    }
    if (kind === "commit" || kind === "revert" || kind === "push" || kind === "create_pr") {
      toast(done.pr_url || done.summary || "Done.");
    }
    return done;
  };

  if (status.isError)
    return (
      <p role="alert" className="m-0 p-sheet text-meta text-ink-3">
        {errorWords(status.error, "Atlas couldn't read this repository's changes.")}
      </p>
    );
  if (!status.data)
    return (
      <div className="p-sheet">
        <Skeleton />
      </div>
    );
  const { branch, ahead = 0, behind = 0, files = [] } = status.data;
  const added = files.reduce((sum, file) => sum + (file.added ?? 0), 0);
  const removed = files.reduce((sum, file) => sum + (file.removed ?? 0), 0);
  const unstaged = files.filter(canStage);
  const anyStaged = files.some(canUnstage);
  const commit = async () => {
    const words = message.trim();
    if (!words) return;
    if (await run("commit", { message: words })) setMessage("");
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3.5">
        <div className="flex min-w-0 items-center gap-2 text-meta">
          <span className="font-medium text-ink">Changes ({files.length})</span>
          <span className="rounded-md bg-paper-3 px-1.5 py-0.5 text-faint text-ink-3">Unified</span>
          <span
            className="tabular-nums text-faint"
            aria-label={`${added} added, ${removed} removed`}
          >
            <span className="text-done">+{added}</span>{" "}
            <span className="text-ink-3">-{removed}</span>
          </span>
          <div className="ml-auto flex items-center gap-1">
            <UndoTurnControl
              sessionId={sessionId}
              onRestored={() => {
                void status.refetch();
                void diff.refetch();
              }}
            />
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Refresh changes"
              title="Refresh"
              onClick={() => {
                void status.refetch();
                void diff.refetch();
              }}
            >
              <Icon name="reload" size="xs" />
            </Button>
          </div>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          <div className="flex items-center gap-1" role="group" aria-label="Which changes">
            {(["Unstaged", "Staged"] as const).map((label) => {
              const pressed = (label === "Staged") === staged;
              return (
                <button
                  key={label}
                  data-raw="chip"
                  type="button"
                  aria-pressed={pressed}
                  onClick={() => setStaged(label === "Staged")}
                  className={cn(
                    "h-[24px] rounded-full px-2.5 text-faint text-ink-3 hover:text-ink",
                    pressed && "bg-paper text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
                  )}
                >
                  {label}
                </button>
              );
            })}
          </div>
          <span
            className="ml-auto min-w-0 truncate font-mono text-faint text-ink-3"
            title={branch ?? ""}
          >
            {branch || "detached"}
          </span>
          {(ahead > 0 || behind > 0) && (
            <span className="tabular-nums text-faint text-ink-3">
              {ahead} ahead · {behind} behind
            </span>
          )}
        </div>
        {files.length === 0 ? (
          <p className="m-0 text-meta text-ink-3">No changes in this workspace.</p>
        ) : (
          <ul
            aria-label="Changed files"
            className="m-0 flex list-none flex-col gap-0.5 rounded-[10px] border border-hair p-1.5"
          >
            <li>
              <button
                data-raw="row"
                type="button"
                aria-pressed={selected === null}
                onClick={() => setSelected(null)}
                className={cn(
                  "flex h-[26px] w-full items-center rounded-md px-2 text-left text-faint text-ink-3 hover:bg-paper-3 hover:text-ink",
                  selected === null &&
                    "bg-paper text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] hover:bg-paper",
                )}
              >
                All files
              </button>
            </li>
            {files.map((file) => (
              <li
                key={file.path}
                data-file={file.path}
                className={cn(
                  "group/file flex min-w-0 items-center gap-1.5 rounded-md pr-1 hover:bg-paper-3",
                  selected === file.path &&
                    "bg-paper shadow-[inset_0_0_0_1px_var(--color-hair)] hover:bg-paper",
                )}
              >
                <button
                  data-raw="row"
                  type="button"
                  aria-pressed={selected === file.path}
                  aria-label={`${file.path}, ${file.status}`}
                  title={file.path}
                  onClick={() => setSelected(file.path)}
                  className="flex h-[26px] min-w-0 flex-1 items-center gap-2 px-2 text-left text-meta"
                >
                  <span
                    className={cn(
                      "w-4 flex-none font-mono text-faint font-medium",
                      statusTone(file.status),
                    )}
                  >
                    {file.status}
                  </span>
                  <span className="min-w-0 flex-1 truncate font-mono text-faint text-ink">
                    {fileBasename(file.path)}
                  </span>
                  <span className="flex-none tabular-nums text-faint">
                    {(file.added ?? 0) > 0 && <span className="text-done">+{file.added} </span>}
                    {(file.removed ?? 0) > 0 && <span className="text-ink-3">-{file.removed}</span>}
                  </span>
                </button>
                {canStage(file) && (
                  <Button
                    variant="faint"
                    size="sm"
                    aria-label={`Stage ${file.path}`}
                    disabled={action.isPending}
                    onClick={() => void run("stage", { paths: [file.path] })}
                  >
                    Stage
                  </Button>
                )}
                {canUnstage(file) && (
                  <Button
                    variant="faint"
                    size="sm"
                    aria-label={`Unstage ${file.path}`}
                    disabled={action.isPending}
                    onClick={() => void run("unstage", { paths: [file.path] })}
                  >
                    Unstage
                  </Button>
                )}
                {canRevert(file) && (
                  <Button
                    variant={arming === file.path ? "deny" : "faint"}
                    size="sm"
                    aria-label={
                      arming === file.path ? `Confirm revert ${file.path}` : `Revert ${file.path}`
                    }
                    disabled={action.isPending}
                    onBlur={() => setArming((now) => (now === file.path ? null : now))}
                    onClick={() => {
                      if (arming === file.path) {
                        setArming(null);
                        void run("revert", { paths: [file.path] });
                      } else setArming(file.path);
                    }}
                  >
                    <Icon name="undo" size="xs" />
                    {arming === file.path ? "Confirm" : "Revert"}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        <DiffView
          key={`${selected ?? ""}:${staged}`}
          path={selected}
          read={diff}
          onComment={onComment}
        />
      </div>
      <form
        aria-label="Commit"
        className="flex flex-none items-center gap-1.5 border-t border-hair bg-paper px-3 py-2"
        onSubmit={(event) => {
          event.preventDefault();
          void commit();
        }}
      >
        <Button
          type="button"
          size="sm"
          variant="ghost"
          disabled={action.isPending || unstaged.length === 0}
          onClick={() => void run("stage", { paths: unstaged.map((file) => file.path) })}
        >
          <Icon name="check" size="xs" />
          Stage all
        </Button>
        <input
          type="text"
          aria-label="Commit message"
          placeholder="Commit message"
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          className="h-[30px] min-w-0 flex-1 rounded-md bg-paper px-2.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
        />
        <Button
          type="submit"
          size="sm"
          variant="primary"
          disabled={action.isPending || !message.trim() || !anyStaged}
        >
          Commit
        </Button>
      </form>
      <PushAndPrBar busy={action.isPending} onRun={run} />
    </div>
  );
}

function DiffView({
  path,
  read,
  onComment,
}: {
  path: string | null;
  read: ReturnType<typeof useCodeGitDiff>;
  onComment: ((text: string) => void) | undefined;
}) {
  const box = useBoxHandles();
  const [commenting, setCommenting] = useState(false);
  const [note, setNote] = useState("");
  const send = () => {
    const words = note.trim();
    if (!words) return;
    const text = path ? `Review note on \`${path}\`: ${words}` : `Review note: ${words}`;
    if (onComment) onComment(text);
    else if (box?.put(text, path ? `Note on ${path}` : "Review note")) box.focus();
    else {
      void navigator.clipboard?.writeText(text);
      toast("Copied the note. Paste it into your message.");
    }
    setNote("");
    setCommenting(false);
  };
  if (read.isError)
    return (
      <p role="alert" className="m-0 text-meta text-ink-3">
        {errorWords(read.error, "Atlas couldn't read this diff.")}
      </p>
    );
  if (!read.data) return <Skeleton />;
  const { diff, truncated } = read.data;
  const lines = diff ? diff.split("\n") : [];
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate font-mono text-faint text-ink-3">
          {path ?? "All files"}
        </span>
        <Button
          variant="faint"
          size="sm"
          aria-pressed={commenting}
          onClick={() => setCommenting((open) => !open)}
        >
          <Icon name="pen" size="xs" />
          Comment
        </Button>
      </div>
      {commenting && (
        <div className="flex flex-col gap-1.5">
          <Textarea
            aria-label="Review note"
            placeholder={path ? `A note on ${path} for Atlas` : "A note on these changes for Atlas"}
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
          <div className="flex justify-end gap-1">
            <Button size="sm" variant="ghost" onClick={() => setCommenting(false)}>
              Cancel
            </Button>
            <Button size="sm" variant="primary" disabled={!note.trim()} onClick={send}>
              Send to Atlas Code
            </Button>
          </div>
        </div>
      )}
      {truncated && (
        <p className="m-0 text-faint text-ink-3">
          Diff output was shortened to keep this view fast.
        </p>
      )}
      {lines.length === 0 ? (
        <p className="m-0 text-meta text-ink-3">No diff to show here.</p>
      ) : (
        <pre
          aria-label="Unified diff"
          className="m-0 overflow-x-auto rounded-md border border-hair bg-paper p-3 font-mono text-faint leading-relaxed"
        >
          {lines.map((line, index) => (
            <div
              key={index}
              className={cn(
                line.startsWith("+") && !line.startsWith("+++")
                  ? "text-done"
                  : line.startsWith("-") && !line.startsWith("---")
                    ? "text-ink"
                    : line.startsWith("@@") || line.startsWith("diff --git")
                      ? "text-ink-3"
                      : "text-ink-2",
              )}
            >
              {line || " "}
            </div>
          ))}
        </pre>
      )}
    </div>
  );
}

/** Each shell command Atlas ran in the chat, oldest first. */
function shellSteps(messages: readonly TranscriptMessage[]): ToolStep[] {
  const steps: ToolStep[] = [];
  for (const message of messages) {
    if (message.role !== "atlas") continue;
    for (const part of message.parts)
      if (part.kind === "tool" && (part.name === "CodeShell" || part.detail?.kind === "shell"))
        steps.push(part);
  }
  return steps;
}

function TerminalTab({
  sessionId,
  steps,
  runs,
  setRuns,
  detectedUrl,
  onOpenBrowser,
}: {
  sessionId: string;
  steps: readonly ToolStep[];
  runs: readonly ManualRun[];
  setRuns: Dispatch<SetStateAction<ManualRun[]>>;
  detectedUrl: string | null;
  onOpenBrowser: (url: string) => void;
}) {
  const run = useCodeRunCommand();
  const [draft, setDraft] = useState("");
  const [recalled, setRecalled] = useState<number | null>(null);
  const busy = runs.some((entry) => entry.running);
  const change = (id: number, patch: Partial<ManualRun>) =>
    setRuns((all) => all.map((entry) => (entry.id === id ? { ...entry, ...patch } : entry)));

  const submit = async () => {
    const command = draft.trim();
    if (!command || busy) return;
    const id = runs.length;
    setRuns([...runs, { id, command, running: true, output: "" }]);
    setDraft("");
    setRecalled(null);
    const res = await attempt(run.mutateAsync({ session_id: sessionId, command }));
    if (!res.ok) {
      change(id, {
        running: false,
        error: errorWords(res.error, "Atlas couldn't run that command."),
      });
      return;
    }
    const done = res.value;
    if (!("output" in done)) {
      change(id, { running: false });
      return;
    }
    change(id, {
      running: false,
      exitCode: done.exit_code ?? null,
      output: done.output,
      timedOut: !!done.timed_out,
      sandboxed: !!done.sandboxed,
      spilledPath: done.spilled_path ?? null,
    });
  };

  const recall = (step: 1 | -1) => {
    const next = recalled === null ? (step < 0 ? runs.length - 1 : null) : recalled + step;
    if (next === null || runs.length === 0) return;
    if (next >= runs.length) {
      setRecalled(null);
      setDraft("");
      return;
    }
    const at = Math.max(0, next);
    setRecalled(at);
    setDraft(runs[at]?.command ?? "");
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {steps.length === 0 && runs.length === 0 ? (
        <p className="m-0 flex-1 p-sheet text-meta text-ink-3">
          Shell commands run by Atlas Code appear here.
        </p>
      ) : (
        <ol
          aria-label="Shell commands"
          className="m-0 flex min-h-0 flex-1 list-none flex-col gap-3 overflow-y-auto p-3.5"
        >
          {steps.map((step) => (
            <CommandCard key={step.callId} entry={stepEntry(step)} />
          ))}
          {runs.map((entry) => (
            <CommandCard key={`manual-${entry.id}`} entry={manualEntry(entry)} />
          ))}
        </ol>
      )}
      {detectedUrl && (
        <div className="flex flex-none items-center gap-2 border-t border-hair bg-paper px-3 py-2 text-meta">
          <span aria-hidden="true" className="h-1.5 w-1.5 flex-none rounded-full bg-done" />
          <span className="min-w-0 flex-1 truncate text-ink-2">
            Dev server listening on{" "}
            <code className="font-mono text-faint text-ink">{detectedUrl}</code>
          </span>
          <Button variant="quiet" size="sm" onClick={() => onOpenBrowser(detectedUrl)}>
            Open Browser
          </Button>
        </div>
      )}
      <form
        aria-label="Run a command"
        className="flex flex-none items-center gap-1.5 border-t border-hair bg-paper px-3 py-2"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <span aria-hidden="true" className="flex-none font-mono text-meta text-ink-3">
          $
        </span>
        <input
          type="text"
          aria-label="Run shell command"
          placeholder="Run a command in this workspace…"
          value={draft}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => {
            setDraft(event.target.value);
            setRecalled(null);
          }}
          onKeyDown={(event) => {
            if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
            event.preventDefault();
            recall(event.key === "ArrowUp" ? -1 : 1);
          }}
          className="h-[30px] min-w-0 flex-1 rounded-md bg-paper px-2.5 font-mono text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
        />
        {runs.length > 0 && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={busy}
            onClick={() => {
              setRuns([]);
              setRecalled(null);
            }}
          >
            Clear
          </Button>
        )}
        <Button type="submit" size="sm" variant="primary" disabled={busy || !draft.trim()}>
          Run
        </Button>
      </form>
    </div>
  );
}
