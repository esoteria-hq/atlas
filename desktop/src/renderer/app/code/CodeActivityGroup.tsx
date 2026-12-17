// A run of the coding agent's tool calls folded into one calm line ("Worked · Explored 3 files,
// edited 2, ran 1 command") that opens to a compact list of what it did.
import { useState } from "react";
import type { CodingJobStep } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";

type StepKind = "read" | "search" | "edit" | "command" | "web" | "plan" | "other";

const KINDS: Record<string, StepKind> = {
  bash: "command",
  shell: "command",
  terminal: "command",
  exec_command: "command",
  execute_command: "command",
  run_command: "command",
  command_execution: "command",
  local_shell: "command",
  read: "read",
  read_file: "read",
  view: "read",
  edit: "edit",
  edit_file: "edit",
  replace_in_file: "edit",
  text_editor: "edit",
  str_replace_editor: "edit",
  multiedit: "edit",
  write: "edit",
  write_file: "edit",
  create_file: "edit",
  delete_file: "edit",
  patch: "edit",
  apply_patch: "edit",
  file_change: "edit",
  notebookedit: "edit",
  glob: "search",
  find_files: "search",
  search_files: "search",
  list: "search",
  list_files: "search",
  list_dir: "search",
  ls: "search",
  grep: "search",
  grep_search: "search",
  webfetch: "web",
  web_fetch: "web",
  fetch_url: "web",
  websearch: "web",
  web_search: "web",
  todowrite: "plan",
  todoread: "plan",
  update_plan: "plan",
};

const VERBS: Record<StepKind, string> = {
  read: "Read",
  search: "Searched",
  edit: "Edited",
  command: "Ran",
  web: "Fetched",
  plan: "Planned",
  other: "Used",
};

const STEP_DONE = new Set(["completed", "done", "ok", "success"]);
const STEP_FAILED = new Set(["error", "failed"]);

/** What kind of work a tool did, by the agent's own name for it. */
function stepKind(tool: string): StepKind {
  const lowered = tool.toLowerCase();
  const bare = lowered.replace(/^(developer|acp|pi|mcp)__/, "");
  return KINDS[lowered] ?? KINDS[bare] ?? "other";
}

const settled = (step: CodingJobStep) =>
  STEP_DONE.has(step.status.toLowerCase()) || STEP_FAILED.has(step.status.toLowerCase());

const plural = (count: number, one: string, many: string) => (count === 1 ? one : many);

function baseName(title: string): string {
  const first = title.trim().split(/\s+/)[0] ?? "";
  const cut = first.lastIndexOf("/");
  return cut < 0 ? first : first.slice(cut + 1);
}

/** The present-tense words for the step still running: "running tests", "editing app.py". */
function doingNow(step: CodingJobStep): string {
  const kind = stepKind(step.tool);
  const title = step.title.trim();
  if (kind === "command") {
    if (/\b(test|tests|pytest|vitest|jest|spec)\b/i.test(title)) return "running tests";
    if (/\b(build|tsc|typecheck|compile)\b/i.test(title)) return "building";
    if (/\b(lint|eslint|ruff)\b/i.test(title)) return "linting";
    if (/\b(install|npm i|bun i|pip)\b/i.test(title)) return "installing";
    return "running a command";
  }
  if (kind === "edit") return title ? `editing ${baseName(title)}` : "editing";
  if (kind === "read") return title ? `reading ${baseName(title)}` : "reading";
  if (kind === "search") return "searching the code";
  if (kind === "web") return "reading the web";
  if (kind === "plan") return "planning";
  return "working";
}

/**
 * The folded line for a run of steps: "Working · Read 3 files, edited 2, running tests…" while
 * one still runs, "Worked · Explored 3 files, edited 2, ran 1 command" when all are done.
 */
function summarizeSteps(steps: readonly CodingJobStep[], running: boolean, fresh = true): string {
  const count = (kind: StepKind) => steps.filter((step) => stepKind(step.tool) === kind);
  const reads = count("read").length;
  const searches = count("search").length;
  const edits = new Set(count("edit").map((step) => step.title.trim() || step.tool)).size;
  const commands = count("command").length;
  const web = count("web").length;
  const others = count("other").length;
  const live = running ? [...steps].reverse().find((step) => !settled(step)) : undefined;
  const liveKind = live ? stepKind(live.tool) : null;

  const parts: string[] = [];
  if (reads > 0)
    parts.push(
      running
        ? `read ${reads} ${plural(reads, "file", "files")}`
        : `explored ${reads} ${plural(reads, "file", "files")}`,
    );
  if (searches > 0) parts.push(`searched ${searches} ${plural(searches, "time", "times")}`);
  if (edits > 0) parts.push(`edited ${edits}`);
  if (commands > 0 && !(liveKind === "command" && commands === 1))
    parts.push(`ran ${commands} ${plural(commands, "command", "commands")}`);
  if (web > 0) parts.push(`read ${web} web ${plural(web, "page", "pages")}`);
  if (others > 0) parts.push(`used ${others} ${plural(others, "tool", "tools")}`);
  if (live) parts.push(`${doingNow(live)}…`);
  if (parts.length === 0) parts.push(running ? (fresh ? "getting started…" : "thinking…") : "done");

  const said = parts.join(", ");
  return `${running ? "Working" : "Worked"} · ${said.charAt(0).toUpperCase()}${said.slice(1)}`;
}

export function CodeActivityGroup({
  steps,
  running,
  fresh = true,
}: {
  steps: readonly CodingJobStep[];
  running: boolean;
  /** No word or step from the agent yet: an empty run reads "getting started", else "thinking". */
  fresh?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const failed = steps.some((step) => STEP_FAILED.has(step.status.toLowerCase()));
  const summary = summarizeSteps(steps, running, fresh);
  if (steps.length === 0)
    return (
      <p className="m-0 flex min-w-0 items-center gap-2.5 px-3 py-2 text-meta text-ink-3">
        <Icon name="clock" size="xs" className="flex-none text-ink-2" />
        <span className="min-w-0 flex-1 truncate">{summary}</span>
      </p>
    );
  return (
    <section
      aria-label="Agent activity"
      className="flex flex-col rounded-paper border border-hair-2 bg-paper"
    >
      <button
        data-raw="row"
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
        className="flex w-full min-w-0 items-center gap-2.5 rounded-paper px-3 py-2 text-left text-meta text-ink-2 transition-colors hover:bg-paper-2 hover:text-ink"
      >
        <Icon
          name={running ? "clock" : failed ? "alert" : "check"}
          size="xs"
          className={cn("flex-none", running || failed ? "text-ink" : "text-ink-3")}
        />
        <span className="min-w-0 flex-1 truncate">{summary}</span>
        <span className="flex flex-none items-center gap-1 text-faint text-ink-3">
          {open ? "Hide" : "Details"}
          <Icon name={open ? "chevu" : "down"} size="xs" />
        </span>
      </button>
      {open && (
        <ul
          aria-label="Its steps"
          className="m-0 flex list-none flex-col gap-px border-t border-hair-2 px-1.5 py-1.5"
        >
          {steps.map((step, at) => (
            <StepRow key={at} step={step} />
          ))}
        </ul>
      )}
    </section>
  );
}

function StepRow({ step }: { step: CodingJobStep }) {
  const [shown, setShown] = useState(false);
  const kind = stepKind(step.tool);
  const status = step.status.toLowerCase();
  const failed = STEP_FAILED.has(status);
  const done = STEP_DONE.has(status);
  const output = step.output?.trim();
  const title = step.title.trim() || step.tool;
  return (
    <li className="flex min-w-0 flex-col">
      <div className="flex min-w-0 items-center gap-2 rounded-[6px] px-1.5 py-1 text-faint text-ink-2">
        <Icon
          name={failed ? "alert" : done ? "check" : "clock"}
          size="xs"
          className={cn("flex-none", failed ? "text-ink" : "text-ink-3")}
        />
        <span className="w-[58px] flex-none text-ink-3">{VERBS[kind]}</span>
        <span
          title={title}
          className={cn(
            "min-w-0 flex-1 truncate",
            kind === "other" || kind === "plan" ? "" : "font-mono",
          )}
        >
          {title}
        </span>
        {output && (
          <button
            data-raw="chip"
            type="button"
            aria-expanded={shown}
            aria-label={shown ? `Hide output of ${title}` : `Show output of ${title}`}
            onClick={() => setShown((was) => !was)}
            className="flex-none rounded-full px-1.5 py-px text-label text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink aria-expanded:bg-paper-3 aria-expanded:text-ink"
          >
            Output
          </button>
        )}
      </div>
      {output && shown && (
        <pre className="mx-1.5 mt-0.5 mb-1.5 max-h-56 overflow-auto rounded-inset border border-hair-2 bg-paper-2 px-2.5 py-2 font-mono text-faint whitespace-pre-wrap text-ink-2">
          {output}
        </pre>
      )}
    </li>
  );
}
