// Terminal command card and entry builders for Atlas Code's side-pane Terminal tab.
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import type { ToolStep } from "../../store/chat";

export interface ManualRun {
  id: number;
  command: string;
  running: boolean;
  output: string;
  exitCode?: number | null;
  timedOut?: boolean;
  sandboxed?: boolean;
  spilledPath?: string | null;
  error?: string | null;
}

interface CommandEntry {
  dataAttr: Record<string, string | number>;
  command: string;
  tags: readonly string[];
  said: string;
  statusClass: string;
  output: string;
  running: boolean;
  spilledPath?: string | null;
}

export function manualEntry(entry: ManualRun): CommandEntry {
  const said = entry.running
    ? "running"
    : entry.error
      ? "failed"
      : entry.timedOut
        ? "timed out"
        : entry.exitCode == null
          ? "done"
          : `exit ${entry.exitCode}`;
  const ok = !entry.running && !entry.error && !entry.timedOut && (entry.exitCode ?? 0) === 0;
  return {
    dataAttr: { "data-manual-run": entry.id },
    command: entry.command,
    tags: entry.sandboxed ? ["Manual", "sandboxed"] : ["Manual"],
    said,
    statusClass: ok ? "text-done" : "text-ink",
    output: entry.error ?? entry.output,
    running: entry.running,
    spilledPath: entry.spilledPath ?? null,
  };
}

export function stepEntry(step: ToolStep): CommandEntry {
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
  const tags = [shell?.sandboxed && "sandboxed", shell?.timed_out && "timed out"].filter(
    (tag): tag is string => Boolean(tag),
  );
  return {
    dataAttr: { "data-shell-step": step.callId },
    command,
    tags,
    said,
    statusClass: running ? "text-ink-3" : exit === 0 || said === "done" ? "text-done" : "text-ink",
    output: step.output || shell?.output || "",
    running,
  };
}

export function CommandCard({ entry }: { entry: CommandEntry }) {
  return (
    <li
      {...entry.dataAttr}
      className="flex flex-col overflow-hidden rounded-md border border-hair bg-paper"
    >
      <div className="flex min-w-0 items-center gap-2 border-b border-hair-2 px-3 py-1.5">
        <Icon name="term" size="xs" />
        <code
          className="min-w-0 flex-1 truncate font-mono text-faint text-ink"
          title={entry.command}
        >
          {entry.command}
        </code>
        {entry.tags.map((tag) => (
          <span key={tag} className="rounded-[6px] bg-paper-3 px-2 text-faint text-ink-3">
            {tag}
          </span>
        ))}
        <span role="status" className={cn("flex-none tabular-nums text-faint", entry.statusClass)}>
          {entry.said}
        </span>
      </div>
      {entry.output ? (
        <pre
          aria-label={`Output of ${entry.command}`}
          className="m-0 max-h-72 overflow-auto bg-well p-3 font-mono text-faint leading-relaxed whitespace-pre-wrap text-ink-2"
        >
          {entry.output}
        </pre>
      ) : (
        <p className="m-0 px-3 py-2 text-faint text-ink-3">
          {entry.running ? "Waiting for output" : "No output."}
        </p>
      )}
      {entry.spilledPath && (
        <p className="m-0 border-t border-hair-2 px-3 py-1.5 font-mono text-faint text-ink-3">
          Full output: {entry.spilledPath}
        </p>
      )}
    </li>
  );
}
