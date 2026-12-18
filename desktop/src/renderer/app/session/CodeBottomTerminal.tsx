// Collapsible bottom-docked Terminal drawer for Atlas Code sessions: shows a compact status bar
// when collapsed and expands into a live shell log + interactive command input.
import { useStore } from "@nanostores/react";
import { type ReactNode, useState } from "react";
import type { CodeSessionView } from "../../../contract/generated";
import { useCodeRunCommand } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useModKey } from "../../lib/use-window-key";
import { cn } from "../../lib/utils";
import type { ToolStep, TranscriptMessage } from "../../store/chat";
import { useChatStores } from "./chat-context";

const baseName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() || path;

const errorWords = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback;

const isMac = () => typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

/** Each shell command Atlas ran in the chat, oldest first. */
function shellSteps(messages: readonly TranscriptMessage[]): ToolStep[] {
  const steps: ToolStep[] = [];
  for (const message of messages) {
    if (message.role !== "atlas") continue;
    for (const part of message.parts) {
      if (part.kind === "tool" && (part.name === "CodeShell" || part.detail?.kind === "shell")) {
        steps.push(part);
      }
    }
  }
  return steps;
}

interface ManualRun {
  id: number;
  command: string;
  running: boolean;
  exitCode: number | null;
  output: string;
  timedOut: boolean;
  sandboxed: boolean;
  spilledPath: string | null;
  error: string | null;
}

interface StatusBadge {
  label: string;
  tone: "idle" | "ok" | "bad";
}

function latestStatus(steps: readonly ToolStep[], runs: readonly ManualRun[]): StatusBadge {
  const lastRun = runs.at(-1);
  if (lastRun) {
    if (lastRun.running) return { label: "Running", tone: "idle" };
    if (lastRun.error) return { label: "failed", tone: "bad" };
    if (lastRun.timedOut) return { label: "timed out", tone: "bad" };
    if (lastRun.exitCode === null) return { label: "done", tone: "ok" };
    return {
      label: `exit ${lastRun.exitCode}`,
      tone: lastRun.exitCode === 0 ? "ok" : "bad",
    };
  }
  const lastStep = steps.at(-1);
  if (lastStep) {
    const shell = lastStep.detail?.kind === "shell" ? lastStep.detail : null;
    if (lastStep.state === "running" || shell?.running) return { label: "Running", tone: "idle" };
    if (typeof shell?.exit_code === "number") {
      return {
        label: `exit ${shell.exit_code}`,
        tone: shell.exit_code === 0 ? "ok" : "bad",
      };
    }
    if (lastStep.state === "failed") return { label: "failed", tone: "bad" };
    return { label: "done", tone: "ok" };
  }
  return { label: "Ready", tone: "idle" };
}

function statusClass(tone: StatusBadge["tone"]): string {
  if (tone === "ok") return "text-done";
  if (tone === "bad") return "text-ink";
  return "text-ink-3";
}

export function CodeBottomTerminal({
  sessionId,
  codeSession,
  open,
  onToggle,
}: {
  sessionId: string;
  codeSession: CodeSessionView;
  open: boolean;
  onToggle: () => void;
}): ReactNode {
  const chat = useStore(useChatStores().chat.$chat);
  const steps = chat.sessionId === sessionId ? shellSteps(chat.messages) : [];
  const run = useCodeRunCommand();
  const [shownSession, setShownSession] = useState(sessionId);
  const [runs, setRuns] = useState<ManualRun[]>([]);
  const [draft, setDraft] = useState("");
  const [recalled, setRecalled] = useState<number | null>(null);

  if (shownSession !== sessionId) {
    setShownSession(sessionId);
    setRuns([]);
    setDraft("");
    setRecalled(null);
  }

  const worktree = baseName(codeSession.workspace_root);
  const branch = codeSession.branch || "detached";
  const where = `${worktree} · ${branch}`;
  const status = latestStatus(steps, runs);
  const busy = runs.some((entry) => entry.running);

  const change = (id: number, patch: Partial<ManualRun>) =>
    setRuns((all) => all.map((entry) => (entry.id === id ? { ...entry, ...patch } : entry)));

  const submit = async () => {
    const command = draft.trim();
    if (!command || busy) return;
    const id = runs.length;
    setRuns((all) => [
      ...all,
      {
        id,
        command,
        running: true,
        exitCode: null,
        output: "",
        timedOut: false,
        sandboxed: false,
        spilledPath: null,
        error: null,
      },
    ]);
    setDraft("");
    setRecalled(null);
    try {
      const done = await run.mutateAsync({ session_id: sessionId, command });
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
    } catch (error) {
      change(id, { running: false, error: errorWords(error, "Atlas couldn't run that command.") });
    }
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

  useModKey("j", onToggle);

  if (!open) {
    return (
      <button
        data-raw="row"
        data-code-bottom-terminal="collapsed"
        type="button"
        aria-label="Open terminal"
        aria-expanded={false}
        onClick={onToggle}
        className="flex h-[30px] w-full flex-none items-center gap-2 border-t border-hair bg-paper-2 px-3.5 text-faint text-ink-3 hover:bg-paper-3 hover:text-ink"
      >
        <Icon name="term" size="xs" />
        <span className="font-medium text-ink-2">Terminal</span>
        <span className="min-w-0 truncate font-mono text-faint text-ink-3">{where}</span>
        <span role="status" className={cn("flex-none tabular-nums", statusClass(status.tone))}>
          {status.label}
        </span>
        <span className="ml-auto flex-none font-mono text-faint text-ink-3">
          {isMac() ? "⌘J" : "Ctrl+J"}
        </span>
      </button>
    );
  }

  return (
    <section
      aria-label="Terminal"
      data-code-bottom-terminal="expanded"
      className="flex h-[210px] flex-none flex-col border-t border-hair-2 bg-paper-2"
    >
      <div className="flex h-8 flex-none items-center justify-between gap-2 border-b border-hair px-3">
        <div className="flex min-w-0 items-center gap-2">
          <Icon name="term" size="xs" />
          <span className="text-faint font-medium text-ink">Terminal</span>
          <span className="min-w-0 truncate font-mono text-faint text-ink-3">{where}</span>
          <span
            role="status"
            className={cn("flex-none tabular-nums text-faint", statusClass(status.tone))}
          >
            {status.label}
          </span>
        </div>
        <div className="flex flex-none items-center gap-1">
          <Button
            type="button"
            variant="faint"
            size="sm"
            disabled={runs.length === 0}
            onClick={() => {
              setRuns([]);
              setRecalled(null);
            }}
          >
            Clear
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Close terminal"
            title="Close terminal"
            onClick={onToggle}
          >
            <Icon name="x" size="xs" />
          </Button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto bg-paper px-3.5 py-2 font-mono text-faint">
        {steps.length === 0 && runs.length === 0 ? (
          <p className="m-0 text-faint text-ink-3">Shell commands run by Atlas Code appear here.</p>
        ) : (
          <ol aria-label="Shell commands" className="m-0 flex list-none flex-col gap-2.5 p-0">
            {steps.map((step) => (
              <ShellEntry key={step.callId} step={step} />
            ))}
            {runs.map((entry) => (
              <ManualEntry key={`manual-${entry.id}`} entry={entry} />
            ))}
          </ol>
        )}
      </div>

      <form
        aria-label="Run shell command"
        className="flex flex-none items-center gap-2 border-t border-hair bg-paper-2 px-3.5 py-1.5"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <span aria-hidden="true" className="flex-none font-mono text-faint text-ink-3">
          $
        </span>
        <input
          type="text"
          aria-label="Run shell command"
          placeholder={`Run a shell command in ${worktree}...`}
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
          className="h-6 min-w-0 flex-1 bg-transparent font-mono text-faint text-ink outline-none placeholder:text-ink-3"
        />
      </form>
    </section>
  );
}

function ShellEntry({ step }: { step: ToolStep }) {
  const shell = step.detail?.kind === "shell" ? step.detail : null;
  const command =
    typeof step.arguments.command === "string"
      ? step.arguments.command
      : typeof step.arguments.job_id === "string"
        ? `job ${step.arguments.job_id}`
        : step.doing || step.did || "Shell";
  const running = step.state === "running" || !!shell?.running;
  const exit = shell?.exit_code;
  const said = running
    ? "running"
    : typeof exit === "number"
      ? `exit ${exit}`
      : step.state === "failed"
        ? "failed"
        : "done";
  const ok = !running && (exit === 0 || said === "done");
  const output = step.output || shell?.output || "";

  return (
    <li data-shell-step={step.callId} className="flex flex-col gap-1">
      <div className="flex min-w-0 items-center gap-2">
        <code className="min-w-0 flex-1 truncate text-ink" title={command}>
          $ {command}
        </code>
        {shell?.sandboxed && (
          <span className="rounded-full bg-paper-2 px-2 text-faint text-ink-3">sandboxed</span>
        )}
        <span
          role="status"
          className={cn(
            "flex-none tabular-nums text-faint",
            running ? "text-ink-3" : ok ? "text-done" : "text-ink",
          )}
        >
          {said}
        </span>
      </div>
      {output ? (
        <pre aria-label={`Output of ${command}`} className="m-0 whitespace-pre-wrap text-ink-2">
          {output}
        </pre>
      ) : running ? (
        <p className="m-0 text-ink-3">Waiting for output</p>
      ) : null}
    </li>
  );
}

function ManualEntry({ entry }: { entry: ManualRun }) {
  const said = entry.running
    ? "running"
    : entry.error
      ? "failed"
      : entry.timedOut
        ? "timed out"
        : entry.exitCode === null
          ? "done"
          : `exit ${entry.exitCode}`;
  const ok = !entry.running && !entry.error && !entry.timedOut && (entry.exitCode ?? 0) === 0;
  const output = entry.error ?? entry.output;

  return (
    <li data-manual-run={entry.id} className="flex flex-col gap-1">
      <div className="flex min-w-0 items-center gap-2">
        <code className="min-w-0 flex-1 truncate text-ink" title={entry.command}>
          $ {entry.command}
        </code>
        <span className="rounded-full bg-paper-2 px-2 text-faint text-ink-3">Manual</span>
        {entry.sandboxed && (
          <span className="rounded-full bg-paper-2 px-2 text-faint text-ink-3">sandboxed</span>
        )}
        <span
          role="status"
          className={cn(
            "flex-none tabular-nums text-faint",
            entry.running ? "text-ink-3" : ok ? "text-done" : "text-ink",
          )}
        >
          {said}
        </span>
      </div>
      {output ? (
        <pre
          aria-label={`Output of ${entry.command}`}
          className="m-0 whitespace-pre-wrap text-ink-2"
        >
          {output}
        </pre>
      ) : entry.running ? (
        <p className="m-0 text-ink-3">Waiting for output</p>
      ) : null}
      {entry.spilledPath && <p className="m-0 text-ink-3">Full output: {entry.spilledPath}</p>}
    </li>
  );
}
