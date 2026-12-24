// An Atlas Code reply's trace, drawn in the thread without bubbles: its thinking, its reads and
// searches grouped on one line, its edits as inline diffs, its shell steps with their live output,
// the reviewer's read-only check, and any other step as one quiet line.
import { useState } from "react";
import type { CodeDiagnostic, ReasoningThoughtPayload } from "../../../contract/generated";
import { useCodeSessionCreate } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { ToolStep } from "../../store/chat";
import { useNavigator } from "../../store/nav";
import { useChatStores } from "./chat-context";

/** Steps that only look at the workspace, drawn together on one line when they come in a row. */
export const READ_TOOLS: ReadonlySet<string> = new Set([
  "CodeRead",
  "CodeGrep",
  "CodeGlob",
  "CodeSymbols",
  "CodeSkill",
]);
export const EDIT_TOOLS: ReadonlySet<string> = new Set(["CodeEdit", "CodeWrite"]);
export const SHELL_TOOLS: ReadonlySet<string> = new Set(["CodeShell", "CodeTerminateJob"]);
export const SCRIPT_TOOL = "CodeScript";
export const ADVISOR_TOOL = "CodeAdvisor";
export const TASK_TOOL = "Task";

/** The most diff lines one card draws; the rest are counted, not drawn. */
const MAX_DIFF_LINES = 400;
/** The most file or query chips a read group's line names before "+N more". */
const MAX_CHIPS = 3;

const CARD = "group/card min-w-0 rounded-[10px] border border-hair-2 bg-paper-2 shadow-sheet";
const SUMMARY =
  "flex min-w-0 cursor-pointer list-none items-center gap-2 px-3 py-2 text-meta text-ink-2 select-none [&::-webkit-details-marker]:hidden";
const QUIET_SUMMARY =
  "flex min-w-0 cursor-pointer list-none items-center gap-2 px-0 py-0.5 text-meta text-ink-3 select-none hover:text-ink [&::-webkit-details-marker]:hidden";
const PEEK_BOX = "mt-1.5 ml-2 overflow-hidden rounded-[10px] border border-hair-2 bg-paper";
const BADGE = "flex-none rounded-full bg-paper-3 px-2 py-px text-label text-ink-2";
const ROW = "flex min-w-0 items-center gap-2 text-meta text-ink-3";

function formatWorked(totalSeconds: number): string {
  const whole = Math.max(1, Math.round(totalSeconds));
  const minutes = Math.floor(whole / 60);
  const seconds = whole % 60;
  return minutes > 0 ? `${minutes}m ${seconds}s` : `${seconds}s`;
}

/** Quiet turn duration line matching Orca's "Worked for 1m 42s" header. */
export function CodeWorkedLine({ seconds }: { seconds: number | null }) {
  if (seconds === null || seconds < 1) return null;
  return (
    <p data-code-worked="" className="m-0 text-faint text-ink-3">
      Worked for {formatWorked(seconds)}
    </p>
  );
}

function argText(step: ToolStep, key: string): string {
  const value = step.arguments[key];
  return typeof value === "string" ? value : "";
}

const readOf = (step: ToolStep) => (step.detail?.kind === "read" ? step.detail : null);
const searchOf = (step: ToolStep) => (step.detail?.kind === "search" ? step.detail : null);
const shellOf = (step: ToolStep) => (step.detail?.kind === "shell" ? step.detail : null);
const scriptOf = (step: ToolStep) => (step.detail?.kind === "script" ? step.detail : null);
const advisorOf = (step: ToolStep) => (step.detail?.kind === "advisor" ? step.detail : null);
const taskOf = (step: ToolStep) => (step.detail?.kind === "task" ? step.detail : null);
const changeOf = (step: ToolStep) =>
  step.detail?.kind === "edit" || step.detail?.kind === "write" ? step.detail : null;

export function isWorktreeTaskStep(step: ToolStep): boolean {
  return (
    step.name === TASK_TOOL &&
    (step.detail?.kind === "task" || step.arguments["isolated_worktree"] === true)
  );
}

const wordsOf = (step: ToolStep) => (step.state === "running" ? step.doing : step.did) || step.name;

function StateMark({ state }: { state: ToolStep["state"] }) {
  return (
    <span aria-hidden="true" className="grid size-4 flex-none place-items-center text-ink-3">
      {state === "running" ? (
        <span className="size-3 rounded-full border-[1.5px] border-hair border-t-ink-2 animate-spin motion-reduce:animate-none" />
      ) : state === "failed" ? (
        <Icon name="x" size="xs" />
      ) : (
        <Icon name="check" size="xs" className="text-done" />
      )}
    </span>
  );
}

const SAID_STATE = { running: "running", done: "done", failed: "failed" } as const;

function Chevron({ end = true }: { end?: boolean }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        end && "ml-auto",
        "flex-none text-ink-3 transition-transform duration-150 group-open/card:rotate-90 motion-reduce:transition-none",
      )}
    >
      <Icon name="chev" size="xs" />
    </span>
  );
}

/** Atlas's reasoning for this reply: open while it thinks, folded to one line once it is done. */
export function CodeThinkingBlock({
  thoughts,
  thought,
  streaming,
}: {
  thoughts?: readonly ReasoningThoughtPayload[] | undefined;
  thought?: string | null | undefined;
  streaming: boolean;
}) {
  const [open, setOpen] = useState(streaming);
  const [wasStreaming, setWasStreaming] = useState(streaming);
  if (streaming !== wasStreaming) {
    setWasStreaming(streaming);
    setOpen(streaming);
  }
  const entries: readonly ReasoningThoughtPayload[] =
    thoughts && thoughts.length > 0 ? thoughts : thought ? [{ text: thought }] : [];
  if (entries.length === 0) return null;
  const count = `${entries.length} ${entries.length === 1 ? "step" : "steps"}`;
  return (
    <details
      data-code-thinking=""
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
      className="group/card min-w-0"
    >
      <summary className={cn(SUMMARY, "w-fit px-0 py-0.5 text-ink-3 hover:text-ink-2")}>
        <Icon name="spark" size="xs" />
        {streaming ? (
          <span className="flex items-baseline gap-1">
            Thinking…<span className="sr-only">, {count}</span>
          </span>
        ) : (
          <span>
            Thought <span className="text-ink-3">· {count}</span>
          </span>
        )}
        <Chevron end={false} />
      </summary>
      <ol className="m-0 mt-1.5 flex list-none flex-col gap-2 border-l-2 border-l-hair py-0.5 pr-0 pl-3 text-meta text-ink-3">
        {entries.map((entry, index) => (
          <li key={index} className="min-w-0">
            {entry.detail?.trim() ? (
              <Markdown text={entry.detail} />
            ) : (
              <p className="m-0 whitespace-pre-wrap">{entry.text}</p>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}

function readLabel(steps: readonly ToolStep[]): string {
  const going = steps.some((step) => step.state === "running");
  const reads = steps.filter((step) => step.name === "CodeRead").length;
  const skills = steps.filter((step) => step.name === "CodeSkill").length;
  const searches = steps.length - reads - skills;
  const parts: string[] = [];
  if (reads > 0) {
    parts.push(`${going ? "Reading" : "Read"} ${reads} ${reads === 1 ? "file" : "files"}`);
  }
  if (searches > 0) {
    if (parts.length === 0) {
      parts.push(
        `${going ? "Searching" : "Searched"} workspace${searches > 1 ? ` (${searches} steps)` : ""}`,
      );
    } else {
      parts.push(searches === 1 ? "1 search" : `${searches} searches`);
    }
  }
  if (skills > 0) {
    const skillWord = skills === 1 ? "1 skill" : `${skills} skills`;
    parts.push(parts.length === 0 ? `${going ? "Loading" : "Loaded"} ${skillWord}` : skillWord);
  }
  return parts.join(" · ");
}

function readTarget(step: ToolStep): string {
  if (step.name === "CodeRead") {
    const path = readOf(step)?.path || argText(step, "path");
    return path.split("/").filter(Boolean).at(-1) ?? path;
  }
  if (step.name === "CodeSkill") {
    return (
      argText(step, "name") ||
      argText(step, "skill") ||
      argText(step, "category") ||
      argText(step, "path")
    );
  }
  if (step.name === "CodeSymbols") {
    const query = argText(step, "query");
    if (query) return query;
    const path = argText(step, "path");
    return path.split("/").filter(Boolean).at(-1) ?? path;
  }
  return argText(step, "pattern") || argText(step, "glob") || argText(step, "path");
}

function groupState(steps: readonly ToolStep[]): ToolStep["state"] {
  if (steps.some((step) => step.state === "running")) return "running";
  if (steps.every((step) => step.state === "failed")) return "failed";
  return "done";
}

/** One or more reads and searches in a row, as one line naming what they looked at. */
export function CodeReadGroup({ steps }: { steps: readonly ToolStep[] }) {
  if (steps.length === 0) return null;
  const targets = [...new Set(steps.map(readTarget).filter(Boolean))];
  const more = targets.length - MAX_CHIPS;
  return (
    <details data-code-reads="" className="group/card min-w-0">
      <summary className={cn(SUMMARY, "px-0 py-0.5 hover:text-ink")}>
        <StateMark state={groupState(steps)} />
        <span className="flex-none">{readLabel(steps)}</span>
        <span className="flex min-w-0 items-center gap-1 overflow-hidden">
          {targets.slice(0, MAX_CHIPS).map((target) => (
            <code
              key={target}
              className="max-w-[24ch] truncate rounded-[4px] bg-paper-3 px-1.5 py-px font-mono text-label text-ink-2"
            >
              {target}
            </code>
          ))}
          {more > 0 && <span className="flex-none text-label text-ink-3">+{more} more</span>}
        </span>
        <Chevron end={false} />
      </summary>
      <ul className="m-0 mt-1 flex list-none flex-col gap-1.5 border-l-2 border-l-hair py-0.5 pr-0 pl-3">
        {steps.map((step) => (
          <ReadStep key={step.callId} step={step} />
        ))}
      </ul>
    </details>
  );
}

function readStepLocation(step: ToolStep): { where: string; scope: string } {
  if (step.name === "CodeRead") {
    return { where: readOf(step)?.path || argText(step, "path"), scope: "" };
  }
  if (step.name === "CodeSkill") {
    const name = argText(step, "name");
    const category = argText(step, "category");
    return {
      where: name || argText(step, "skill") || category,
      scope: name && category ? category : "",
    };
  }
  if (step.name === "CodeSymbols") {
    const query = argText(step, "query");
    const path = argText(step, "path");
    return { where: query || path, scope: query ? path : "" };
  }
  return {
    where: argText(step, "pattern") || argText(step, "glob"),
    scope: argText(step, "path"),
  };
}

function ReadStep({ step }: { step: ToolStep }) {
  const read = readOf(step);
  const search = searchOf(step);
  const { where, scope } = readStepLocation(step);
  const spilled = read?.spilled_path || search?.spilled_path;
  const matches = search?.match_count;
  return (
    <li className="flex min-w-0 flex-col gap-0.5">
      <span className={ROW}>
        <StateMark state={step.state} />
        <span className="flex-none text-ink-2">{wordsOf(step)}</span>
        {where && <code className="min-w-0 truncate font-mono text-faint text-ink-2">{where}</code>}
        {scope && <span className="min-w-0 truncate font-mono text-faint">in {scope}</span>}
        {typeof matches === "number" && (
          <span className="flex-none text-faint">
            {matches} {matches === 1 ? "match" : "matches"}
          </span>
        )}
        <span className="sr-only">({SAID_STATE[step.state]})</span>
      </span>
      {step.state === "failed" && step.summary && (
        <span className="pl-6 text-faint text-ink-3">{step.summary}</span>
      )}
      {spilled && (
        <span className="pl-6 text-faint text-ink-3">
          Full output saved to <code className="font-mono">{spilled}</code>
        </span>
      )}
    </li>
  );
}

function diffLineTone(line: string): string {
  if (line.startsWith("+++") || line.startsWith("---")) return "text-ink-3";
  if (line.startsWith("+")) return "text-done";
  if (line.startsWith("-")) return "text-ink";
  if (line.startsWith("@@") || line.startsWith("diff --git")) return "text-ink-3";
  return "text-ink-2";
}

function diagnosticsSummary(diagnostics: readonly CodeDiagnostic[]): string {
  const errors = diagnostics.filter((item) => item.severity !== "warning").length;
  const warnings = diagnostics.length - errors;
  const parts: string[] = [];
  if (errors > 0) parts.push(`${errors} ${errors === 1 ? "error" : "errors"}`);
  if (warnings > 0) parts.push(`${warnings} ${warnings === 1 ? "warning" : "warnings"}`);
  return parts.join(" · ");
}

/** An edit or new file, its path and line counts on top and its unified diff below. */
export function CodeDiffCard({ step }: { step: ToolStep }) {
  const detail = changeOf(step);
  const path = detail?.path || argText(step, "path");
  const created = detail?.kind === "write" && detail.created === true;
  const added = detail?.added ?? 0;
  const removed = detail?.removed ?? 0;
  const diagnostics = detail?.diagnostics ?? [];
  const lines = detail?.diff ? detail.diff.replace(/\n$/, "").split("\n") : [];
  const hidden = lines.length - MAX_DIFF_LINES;
  return (
    <details data-code-diff="" className="group/card min-w-0">
      <summary className={QUIET_SUMMARY}>
        <span aria-hidden="true" className="grid size-4 flex-none place-items-center text-ink-3">
          <Icon name="pen" size="xs" />
        </span>
        <code className="min-w-0 truncate font-mono text-faint text-ink-2 group-hover/card:text-ink">
          {path || step.doing}
        </code>
        {created && <span className={BADGE}>new</span>}
        {detail && (
          <span className="flex-none font-mono text-faint">
            <span className="text-done">+{added}</span>{" "}
            <span className="text-ink-3">-{removed}</span>
          </span>
        )}
        {diagnostics.length > 0 && (
          <span data-code-diagnostics-badge="" className={BADGE}>
            {diagnosticsSummary(diagnostics)}
          </span>
        )}
        {step.state === "running" && <StateMark state="running" />}
        {step.state === "failed" && <span className={BADGE}>failed</span>}
        <Chevron />
      </summary>
      <div className={PEEK_BOX}>
        {lines.length > 0 ? (
          <pre
            aria-label={`Changes to ${path}`}
            className="m-0 max-h-[360px] overflow-auto px-3 py-2 font-mono text-faint leading-relaxed"
          >
            {lines.slice(0, MAX_DIFF_LINES).map((line, index) => (
              <div key={index} className={diffLineTone(line)}>
                {line || " "}
              </div>
            ))}
            {hidden > 0 && (
              <div className="pt-1 text-ink-3">
                {hidden} more {hidden === 1 ? "line" : "lines"} not shown
              </div>
            )}
          </pre>
        ) : (
          <p className="m-0 px-3 py-2 text-faint text-ink-3">
            {step.state === "running"
              ? step.doing || "Editing"
              : step.summary || "No changes shown."}
          </p>
        )}
        {diagnostics.length > 0 && (
          <ul
            data-code-diagnostics=""
            aria-label="Diagnostics"
            className="m-0 flex list-none flex-col gap-1 border-t border-hair-2 px-3 py-2 text-faint"
          >
            {diagnostics.map((diag, index) => (
              <li
                key={`${diag.file}:${diag.line ?? 0}:${index}`}
                className="flex min-w-0 items-baseline gap-1.5"
              >
                <span
                  className={cn(
                    "flex-none font-medium",
                    diag.severity === "warning" ? "text-ink-3" : "text-ink-2",
                  )}
                >
                  {diag.severity === "warning" ? "warn" : "error"}
                </span>
                <code className="flex-none font-mono text-ink-2">
                  {diag.line ? `${diag.file}:${diag.line}` : diag.file}
                </code>
                <span className="min-w-0 text-ink-2">
                  : {diag.message}
                  {diag.source ? <span className="text-ink-3"> ({diag.source})</span> : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function shellStatus(step: ToolStep): string {
  const detail = shellOf(step);
  if (detail?.timed_out) return "timed out";
  if (step.state === "running" || detail?.running) return "running";
  if (typeof detail?.exit_code === "number") return `exit ${detail.exit_code}`;
  return step.state === "failed" ? "failed" : "done";
}

/** A shell command: live output while it runs, one quiet collapsible line once finished. */
export function CodeShellCard({ step }: { step: ToolStep }) {
  const detail = shellOf(step);
  const jobId = argText(step, "job_id") || detail?.job_id || "";
  const command =
    argText(step, "command") ||
    (step.name === "CodeTerminateJob" && jobId ? `stop job ${jobId}` : step.doing);
  const running = step.state === "running";
  const [open, setOpen] = useState(running);
  const [wasRunning, setWasRunning] = useState(running);
  if (running !== wasRunning) {
    setWasRunning(running);
    setOpen(running);
  }
  const output = running ? (step.output ?? "") : (detail?.output ?? step.output ?? "");
  const status = shellStatus(step);
  return (
    <details
      data-code-shell=""
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
      className="group/card min-w-0"
    >
      <summary className={QUIET_SUMMARY}>
        <StateMark state={step.state} />
        <code className="min-w-0 truncate font-mono text-faint text-ink-2 group-hover/card:text-ink">
          {command}
        </code>
        <span
          role="status"
          className={cn(
            "ml-auto flex-none text-faint",
            status === "running" ? "flex items-center gap-1 text-ink" : "text-ink-3",
          )}
        >
          {status === "running" && (
            <span
              aria-hidden="true"
              className="size-1.5 rounded-full bg-ink-2 animate-[working-dot_1.2s_ease-in-out_infinite] motion-reduce:animate-none"
            />
          )}
          {status}
        </span>
        {detail?.sandboxed === true && <span className={BADGE}>sandboxed</span>}
        <Chevron end={false} />
      </summary>
      <div className={PEEK_BOX}>
        {output ? (
          // Reversed, so the box stays scrolled to its newest line as output streams in, with no
          // effect to scroll it.
          <div className="flex max-h-[260px] flex-col-reverse overflow-auto">
            <pre
              aria-label="Shell output"
              className="m-0 px-3 py-2 font-mono text-faint leading-relaxed whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]"
            >
              {output}
            </pre>
          </div>
        ) : (
          <p className="m-0 px-3 py-2 text-faint text-ink-3">
            {running ? "Waiting for output…" : step.summary || "No output."}
          </p>
        )}
        {detail?.spilled_path && (
          <p className="m-0 border-t border-hair-2 px-3 py-1.5 text-faint text-ink-3">
            Full output saved to <code className="font-mono">{detail.spilled_path}</code>
          </p>
        )}
      </div>
    </details>
  );
}

function scriptStatus(step: ToolStep): string {
  const detail = scriptOf(step);
  if (detail?.timed_out) return "timed out";
  if (step.state === "running") return "running";
  return step.state === "failed" ? "failed" : "done";
}

/** A Code Mode script step: live while running, one quiet collapsible row once done. */
export function CodeScriptCard({ step }: { step: ToolStep }) {
  const detail = scriptOf(step);
  const running = step.state === "running";
  const [open, setOpen] = useState(running);
  const [wasRunning, setWasRunning] = useState(running);
  if (running !== wasRunning) {
    setWasRunning(running);
    setOpen(running);
  }
  const status = scriptStatus(step);
  const toolCalls = detail?.tool_calls ?? 0;
  const code = argText(step, "code").trim();
  const output = running ? (step.output ?? "") : (detail?.output ?? step.output ?? "");
  return (
    <details
      data-code-script=""
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
      className="group/card min-w-0"
    >
      <summary className={QUIET_SUMMARY}>
        <StateMark state={step.state} />
        <span className="flex-none text-ink-2 group-hover/card:text-ink">Script</span>
        {toolCalls > 0 && (
          <>
            <span aria-hidden="true" className="flex-none text-faint text-ink-3">
              ·
            </span>
            <span className="flex-none text-faint text-ink-3">
              {toolCalls === 1 ? "1 call" : `${toolCalls} calls`}
            </span>
          </>
        )}
        {detail?.mutated === true && <span className={BADGE}>mutated</span>}
        <span
          role="status"
          className={cn(
            "ml-auto flex-none text-faint",
            status === "running" ? "flex items-center gap-1 text-ink" : "text-ink-3",
          )}
        >
          {status === "running" && (
            <span
              aria-hidden="true"
              className="size-1.5 rounded-full bg-ink-2 animate-[working-dot_1.2s_ease-in-out_infinite] motion-reduce:animate-none"
            />
          )}
          {status}
        </span>
        <Chevron end={false} />
      </summary>
      <div className={PEEK_BOX}>
        {code && (
          <details data-code-script-code="" className="group/code border-b border-hair-2">
            <summary className="flex min-w-0 cursor-pointer list-none items-center gap-2 px-3 py-1.5 text-faint text-ink-3 select-none hover:text-ink-2 [&::-webkit-details-marker]:hidden">
              <span>View script</span>
              <span
                aria-hidden="true"
                className="ml-auto flex-none text-ink-3 transition-transform duration-150 group-open/code:rotate-90 motion-reduce:transition-none"
              >
                <Icon name="chev" size="xs" />
              </span>
            </summary>
            <pre
              aria-label="Script source"
              className="m-0 max-h-[240px] overflow-auto border-t border-hair-2 px-3 py-2 font-mono text-faint leading-relaxed whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]"
            >
              {code}
            </pre>
          </details>
        )}
        {output ? (
          <div className="flex max-h-[260px] flex-col-reverse overflow-auto">
            <pre
              aria-label="Script output"
              className="m-0 px-3 py-2 font-mono text-faint leading-relaxed whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]"
            >
              {output}
            </pre>
          </div>
        ) : (
          <p className="m-0 px-3 py-2 text-faint text-ink-3">
            {running ? "Running script…" : step.summary || "No output."}
          </p>
        )}
        {detail?.spilled_path && (
          <p className="m-0 border-t border-hair-2 px-3 py-1.5 text-faint text-ink-3">
            Full output saved to <code className="font-mono">{detail.spilled_path}</code>
          </p>
        )}
      </div>
    </details>
  );
}

/** Two or more finished Code Mode scripts in a row, folded into one quiet line. */
export function CodeScriptGroup({ steps }: { steps: readonly ToolStep[] }) {
  if (steps.length === 0) return null;
  const totalCalls = steps.reduce((sum, step) => sum + (scriptOf(step)?.tool_calls ?? 0), 0);
  const mutated = steps.some((step) => scriptOf(step)?.mutated === true);
  return (
    <details data-code-scripts="" className="group/card min-w-0">
      <summary className={QUIET_SUMMARY}>
        <StateMark state={groupState(steps)} />
        <span className="flex-none text-ink-2 group-hover/card:text-ink">
          Ran {steps.length} scripts
          {totalCalls > 0 ? ` · ${totalCalls} ${totalCalls === 1 ? "call" : "calls"}` : ""}
        </span>
        {mutated && <span className={BADGE}>mutated</span>}
        <Chevron />
      </summary>
      <div className="mt-1 flex flex-col gap-1 border-l-2 border-l-hair py-0.5 pl-3">
        {steps.map((step) => (
          <CodeScriptCard key={step.callId} step={step} />
        ))}
      </div>
    </details>
  );
}

function advisorPhaseLabel(phase: string): string {
  if (phase === "plan") return "Plan check";
  if (phase === "working") return "Working review";
  if (phase === "verify") return "Final verification";
  return "Read-only check";
}

/** The reviewer model's read-only check of the work, set apart from Atlas's own words. */
export function CodeAdvisorCard({ step }: { step: ToolStep }) {
  const detail = advisorOf(step);
  const model = detail?.advisor_model?.trim() ?? "";
  const effort = detail?.advisor_effort?.trim() ?? "";
  const phase = detail?.advisor_phase?.trim() ?? "";
  const review = detail?.output?.trim() || step.summary;
  return (
    <section
      data-code-advisor=""
      aria-label="Reviewer"
      className="flex min-w-0 flex-col gap-1.5 rounded-[10px] border border-hair border-l-2 border-l-ink-3 bg-paper px-3.5 py-2.5"
    >
      <header className="flex min-w-0 items-center gap-2 text-meta">
        <span aria-hidden="true" className="flex-none text-ink-2">
          <Icon name="eye" size="xs" />
        </span>
        <span className="flex-none font-medium text-ink">Reviewer</span>
        {model && <code className="min-w-0 truncate font-mono text-faint text-ink-3">{model}</code>}
        {effort && (
          <span className="flex-none rounded bg-paper-2 px-1.5 py-0.5 text-[11px] leading-none text-ink-3">
            {effort}
          </span>
        )}
        <span className="ml-auto flex flex-none items-center gap-1.5 text-faint text-ink-3">
          {step.state === "running" && <StateMark state="running" />}
          {advisorPhaseLabel(phase)}
        </span>
      </header>
      {review ? (
        <div className="min-w-0 text-body text-ink">
          <Markdown text={review} />
        </div>
      ) : (
        <p className="m-0 text-meta text-ink-3">
          {step.state === "running" ? "Reviewing the work…" : "The reviewer had nothing to add."}
        </p>
      )}
    </section>
  );
}

function worktreeTaskStatus(step: ToolStep): string {
  if (step.state === "running") return "running";
  if (step.state === "failed") return "failed";
  const detail = taskOf(step);
  if (detail?.worktree_cleaned === true) return "cleaned up";
  if (detail?.worktree_changed === true) return "modified";
  if (detail?.worktree_changed === false) return "unchanged";
  return "done";
}

/** An isolated-worktree subagent task: description, worktree branch, status, summary, and Open. */
export function CodeWorktreeTaskCard({ step }: { step: ToolStep }) {
  const detail = taskOf(step);
  const { sessions } = useChatStores();
  const navigator = useNavigator();
  const create = useCodeSessionCreate();
  const description =
    detail?.description?.trim() || argText(step, "description").trim() || "Isolated subagent";
  const branch = detail?.worktree_branch?.trim() ?? "";
  const worktreePath = detail?.worktree_path?.trim() ?? "";
  const canOpen = Boolean(worktreePath) && !detail?.worktree_cleaned;
  const status = worktreeTaskStatus(step);
  const opening = create.isPending;
  const body =
    detail?.worktree_summary?.trim() ||
    (step.state === "running" ? "Working in isolated git worktree…" : step.summary.trim());

  const openWorktree = async () => {
    if (!worktreePath) return;
    try {
      const made = await create.mutateAsync({ workspace_root: worktreePath });
      sessions.refresh();
      if ("session" in made) navigator.go("session", { id: made.session.session_id });
    } catch (error) {
      toast(
        error instanceof Error && error.message
          ? error.message
          : "Atlas couldn't open that worktree.",
      );
    }
  };

  return (
    <section data-code-worktree-task="" aria-label="Isolated worktree task" className={CARD}>
      <header className="flex min-w-0 flex-wrap items-center gap-2 px-3 py-2 text-meta text-ink-2">
        <StateMark state={step.state} />
        <span className="min-w-0 truncate font-medium text-ink">{description}</span>
        {branch && (
          <span className={cn(BADGE, "flex max-w-[36ch] items-center gap-1 font-mono")}>
            <Icon name="layers" size="xs" className="text-ink-3" />
            <span className="min-w-0 truncate">{branch}</span>
          </span>
        )}
        <span
          role="status"
          className={cn(
            BADGE,
            "ml-auto",
            status === "running" && "flex items-center gap-1 text-ink",
          )}
        >
          {status === "running" && (
            <span
              aria-hidden="true"
              className="size-1.5 rounded-full bg-ink-2 animate-[working-dot_1.2s_ease-in-out_infinite] motion-reduce:animate-none"
            />
          )}
          {status}
        </span>
        {canOpen && (
          <Button
            type="button"
            variant="quiet"
            size="sm"
            disabled={opening}
            onClick={() => void openWorktree()}
          >
            Open worktree
          </Button>
        )}
      </header>
      {body && <p className="m-0 border-t border-hair-2 px-3 py-2 text-faint text-ink-3">{body}</p>}
    </section>
  );
}

/** Any other step (a task, a to-do list, a web search) as one quiet line. */
export function CodeGenericStep({ step }: { step: ToolStep }) {
  const summary = step.state === "running" ? "" : step.summary.trim();
  return (
    <p data-code-step="" className={cn("m-0", ROW)}>
      <StateMark state={step.state} />
      <span className="flex-none text-ink-2">{wordsOf(step)}</span>
      {summary && <span className="min-w-0 truncate">· {summary}</span>}
      <span className="sr-only">({SAID_STATE[step.state]})</span>
    </p>
  );
}
