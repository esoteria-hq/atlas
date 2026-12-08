// A coding job's own work as it goes, beside the chat in the side pane (the card's Open).
import type { CodingJobEntry, CodingJobStep } from "../../../contract/generated";
import { UNDER_WAY, useCodingJobWork } from "../../api/coding-jobs";
import { CardStatePill } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Skeleton } from "../../components/page";
import { cn } from "../../lib/utils";
import { PILL } from "./CodingJobCard";

/** With `plain`, the head line and Its commits are left out (under a site's change row). */
export function CodingJobView({ jobId, plain = false }: { jobId: string; plain?: boolean }) {
  const work = useCodingJobWork(jobId);
  if (work.isError)
    return (
      <p role="alert" className="m-0 p-5 text-meta text-ink-3">
        {work.error instanceof Error ? work.error.message : "Atlas couldn't read that job's work."}
      </p>
    );
  const read = work.data;
  if (!read)
    return (
      <div className="p-5">
        <Skeleton />
      </div>
    );
  const { card } = read;
  const going = UNDER_WAY.has(card.state);
  return (
    <section
      aria-label={`${card.title}: its work`}
      className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-5"
    >
      {!plain && (
        <header className="flex min-w-0 items-center gap-2">
          <span role="status" className="flex flex-none">
            <CardStatePill state={PILL[card.state]} />
          </span>
          <span className="min-w-0 truncate text-meta text-ink-3">{card.agent}</span>
        </header>
      )}
      {read.cut && <p className="m-0 text-faint text-ink-3">Only its latest steps are shown.</p>}
      <ol aria-label="Its work" className="m-0 flex list-none flex-col gap-3 p-0">
        {read.entries.map((entry, at) => (
          <Entry key={at} entry={entry} />
        ))}
      </ol>
      {read.entries.length === 0 && !read.unavailable && (
        <p className="m-0 text-meta text-ink-3">
          {going ? "Its steps show here as it takes them." : "It took no steps."}
        </p>
      )}
      {read.unavailable && <p className="m-0 text-meta text-ink-3">{read.unavailable}</p>}
      {!going && read.summary && !saidIn(read.entries, read.summary) && (
        <div className="flex flex-col gap-1">
          <h4 className="m-0 text-meta font-medium text-ink-2">Its summary</h4>
          <Markdown text={read.summary} />
        </div>
      )}
      {read.diff && <DiffSection diff={read.diff} />}
      {!plain && (read.commits ?? []).length > 0 && (
        <div className="flex flex-col gap-1">
          <h4 className="m-0 text-meta font-medium text-ink-2">Its commits</h4>
          <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-meta text-ink-2">
            {(read.commits ?? []).map((subject, at) => (
              <li key={at}>{subject}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function saidIn(entries: CodingJobEntry[], summary: string): boolean {
  const words = summary.trim();
  return entries.some((entry) => entry.role === "assistant" && entry.text.trim() === words);
}

function Entry({ entry }: { entry: CodingJobEntry }) {
  const steps = entry.steps ?? [];
  const asked = entry.role === "user";
  const said = entry.text.trim();
  return (
    <li className="flex flex-col gap-1.5">
      {(asked || said) && (
        <span className="text-faint font-medium text-ink-3">{asked ? "Asked" : "The job"}</span>
      )}
      {said && (
        <div className={cn("[overflow-wrap:anywhere]", asked ? "text-ink-2" : "text-ink")}>
          <Markdown text={said} />
        </div>
      )}
      {steps.length > 0 && (
        <ul aria-label="Its steps" className="m-0 flex list-none flex-col gap-0.5 p-0">
          {steps.map((step, at) => (
            <Step key={at} step={step} />
          ))}
        </ul>
      )}
    </li>
  );
}

const STEP_WORDS: Record<string, string> = {
  bash: "Ran a command",
  shell: "Ran a command",
  exec_command: "Ran a command",
  command_execution: "Ran a command",
  local_shell: "Ran a command",
  read: "Read",
  view: "Read",
  edit: "Edited",
  multiedit: "Edited",
  write: "Wrote",
  patch: "Edited files",
  apply_patch: "Edited files",
  file_change: "Edited files",
  notebookedit: "Edited a notebook",
  glob: "Found files",
  list: "Listed files",
  ls: "Listed files",
  grep: "Searched the code",
  webfetch: "Read a web page",
  web_fetch: "Read a web page",
  websearch: "Searched the web",
  web_search: "Searched the web",
  task: "Handed off part of the work",
  subagent: "Handed off part of the work",
  todowrite: "Updated its plan",
  todoread: "Read its plan",
  update_plan: "Updated its plan",
  skill: "Used a skill",
  mcp_tool_call: "Used a tool",
};

function stepWords(tool: string): string {
  const known = STEP_WORDS[tool.toLowerCase()];
  if (known) return known;
  if (tool.includes(".") || tool.startsWith("mcp__")) return "Used a tool";
  const words = tool.replace(/[_-]+/g, " ").trim().toLowerCase();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "A step";
}

const STEP_DONE = new Set(["completed", "done", "ok", "success"]);
const STEP_FAILED = new Set(["error", "failed"]);

function DiffSection({ diff }: { diff: string }) {
  const lines = diff.replace(/\r\n/g, "\n").split("\n");
  return (
    <details className="group flex flex-col gap-2" open>
      <summary className="cursor-pointer text-meta font-medium text-ink-2 select-none">
        Changes
      </summary>
      <pre
        aria-label="Unified diff"
        className="m-0 max-h-80 overflow-auto rounded-lg border border-hairline bg-paper-2 p-2.5 font-mono text-faint leading-5 text-ink"
      >
        {lines.map((line, at) => (
          <div key={at} className={diffLineClass(line)}>
            {line || " "}
          </div>
        ))}
      </pre>
    </details>
  );
}

function diffLineClass(line: string): string {
  if (line.startsWith("+++") || line.startsWith("---") || line.startsWith("diff --git ")) {
    return "font-medium text-ink-2";
  }
  if (line.startsWith("@@")) return "text-ink-3";
  if (line.startsWith("+")) return "bg-paper-3 text-ink";
  if (line.startsWith("-")) return "bg-warn-soft text-warn";
  return "text-ink-2";
}

function Step({ step }: { step: CodingJobStep }) {
  const icon = STEP_DONE.has(step.status)
    ? "check"
    : STEP_FAILED.has(step.status)
      ? "alert"
      : "clock";
  const output = step.output?.trim();
  const header = (
    <div className="flex min-w-0 items-center gap-1.5 text-meta text-ink-2">
      <Icon
        name={icon}
        size="xs"
        className={cn("flex-none", STEP_FAILED.has(step.status) ? "text-warn" : "text-ink-3")}
      />
      <span className="flex-none font-medium">{stepWords(step.tool)}</span>
      {step.title && <span className="min-w-0 truncate text-ink-3">{step.title}</span>}
    </div>
  );
  if (!output) {
    return (
      <li className="flex min-w-0 items-center gap-1.5 text-meta text-ink-2">
        <Icon
          name={icon}
          size="xs"
          className={cn("flex-none", STEP_FAILED.has(step.status) ? "text-warn" : "text-ink-3")}
        />
        <span className="flex-none font-medium">{stepWords(step.tool)}</span>
        {step.title && <span className="min-w-0 truncate text-ink-3">{step.title}</span>}
      </li>
    );
  }
  return (
    <li className="flex min-w-0 flex-col gap-1">
      {header}
      <details className="ml-5 text-faint text-ink-3">
        <summary className="cursor-pointer select-none">Output</summary>
        <pre className="mt-1 mb-0 max-h-48 overflow-auto rounded-md border border-hairline bg-paper-2 p-2 font-mono text-faint whitespace-pre-wrap text-ink-2">
          {output}
        </pre>
      </details>
    </li>
  );
}
