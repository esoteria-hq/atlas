// A coding job's own work as it goes, beside the chat in the side pane (the card's Open).
import { type FormEvent, useState } from "react";
import type { CodingJobEntry, CodingJobStep } from "../../../contract/generated";
import { AlreadyDone } from "../../api";
import { UNDER_WAY, useCodingJobWork, useKeepCodingJob } from "../../api/coding-jobs";
import { useEngine } from "../../api/engine-context";
import { CardStatePill } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { PILL } from "./CodingJobCard";
import { CodingJobDiff } from "./CodingJobDiff";

type PaneTab = "steps" | "changes";

/** With `plain`, the head line, tabs, composer and Its commits are left out (under a site's
 * change row). */
export function CodingJobView({ jobId, plain = false }: { jobId: string; plain?: boolean }) {
  const work = useCodingJobWork(jobId);
  const engine = useEngine();
  const keep = useKeepCodingJob();
  const [tab, setTab] = useState<PaneTab>("steps");
  const [replyText, setReplyText] = useState("");
  const [sending, setSending] = useState(false);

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
  const diffRevision = `${card.state}:${card.changes?.files ?? 0}:${card.changes?.added ?? 0}:${card.changes?.removed ?? 0}`;

  const openFolder = async () => {
    const res = await attempt(engine.request("coding_job.open_folder", { job_id: jobId }));
    if (!res.ok) {
      toast(
        res.error instanceof Error ? res.error.message : "Atlas couldn't open that job's folder.",
      );
      return;
    }
    if (!res.value.opened) toast("Atlas couldn't open that job's folder.");
  };

  const sendReply = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = replyText.trim();
    if (!trimmed || sending) return;
    setSending(true);
    const res = await attempt(
      engine.once("coding_job.reply", {
        job_id: jobId,
        text: trimmed,
        mode: going ? "steer" : "queue",
      }),
    );
    setSending(false);
    if (!res.ok) {
      toast(res.error instanceof Error ? res.error.message : "Atlas couldn't send that follow-up.");
      return;
    }
    if (!(res.value instanceof AlreadyDone)) keep(res.value.card);
    setReplyText("");
    void work.refetch();
    toast(going ? "Sent steer to coding job." : "Sent follow-up to coding job.");
  };

  return (
    <section
      aria-label={`${card.title}: its work`}
      className="flex min-h-0 flex-1 flex-col overflow-hidden"
    >
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-5">
        {!plain && (
          <header className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <span role="status" className="flex flex-none">
                <CardStatePill state={PILL[card.state]} />
              </span>
              <span className="min-w-0 truncate text-meta text-ink-3">{card.agent}</span>
            </div>
            <div className="flex flex-none items-center gap-1.5">
              <Button
                size="sm"
                variant={tab === "steps" ? "primary" : "quiet"}
                aria-pressed={tab === "steps"}
                onClick={() => setTab("steps")}
              >
                Steps
              </Button>
              <Button
                size="sm"
                variant={tab === "changes" ? "primary" : "quiet"}
                aria-pressed={tab === "changes"}
                onClick={() => setTab("changes")}
              >
                {card.changes && card.changes.files > 0
                  ? `Changes (${card.changes.files})`
                  : "Changes"}
              </Button>
              {card.where === "mac" && (
                <Button size="sm" variant="quiet" onClick={() => void openFolder()}>
                  Open folder
                </Button>
              )}
            </div>
          </header>
        )}
        {!plain && tab === "changes" ? (
          <CodingJobDiff jobId={jobId} revision={diffRevision} />
        ) : (
          <>
            {read.cut && (
              <p className="m-0 text-faint text-ink-3">Only its latest steps are shown.</p>
            )}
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
          </>
        )}
      </div>
      {!plain && (
        <form
          onSubmit={(event) => void sendReply(event)}
          className="flex flex-none items-center gap-2 border-t border-hair px-4 py-3"
        >
          <input
            type="text"
            aria-label="Follow up on coding job"
            value={replyText}
            disabled={sending}
            onChange={(event) => setReplyText(event.target.value)}
            placeholder={
              going
                ? "Steer this job…"
                : card.state === "failed"
                  ? "Give instructions to retry…"
                  : "Send a follow-up…"
            }
            className="min-w-0 flex-1 rounded-m border border-hair bg-surface px-3 py-1.5 text-meta text-ink outline-none focus:border-ink-2"
          />
          <Button size="sm" variant="primary" type="submit" disabled={sending || !replyText.trim()}>
            {sending ? "Sending…" : card.state === "failed" ? "Retry" : "Send"}
          </Button>
        </form>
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
  terminal: "Ran a command",
  exec_command: "Ran a command",
  execute_command: "Ran a command",
  run_command: "Ran a command",
  command_execution: "Ran a command",
  local_shell: "Ran a command",
  read: "Read",
  read_file: "Read",
  view: "Read",
  edit: "Edited",
  edit_file: "Edited",
  replace_in_file: "Edited",
  text_editor: "Edited",
  str_replace_editor: "Edited",
  multiedit: "Edited",
  write: "Wrote",
  write_file: "Wrote",
  create_file: "Wrote",
  delete_file: "Deleted",
  patch: "Edited files",
  apply_patch: "Edited files",
  file_change: "Edited files",
  notebookedit: "Edited a notebook",
  glob: "Found files",
  find_files: "Found files",
  search_files: "Found files",
  list: "Listed files",
  list_files: "Listed files",
  list_dir: "Listed files",
  ls: "Listed files",
  grep: "Searched the code",
  grep_search: "Searched the code",
  webfetch: "Read a web page",
  web_fetch: "Read a web page",
  fetch_url: "Read a web page",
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
  const lowered = tool.toLowerCase();
  const known = STEP_WORDS[lowered];
  if (known) return known;
  const bare = lowered.replace(/^(developer|acp|pi)__/, "");
  const bareKnown = STEP_WORDS[bare];
  if (bareKnown) return bareKnown;
  if (tool.includes(".") || lowered.startsWith("mcp__")) return "Used a tool";
  const words = bare.replace(/[_-]+/g, " ").trim();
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
  if (line.startsWith("-")) return "bg-paper text-ink-3";
  return "text-ink-2";
}

function Step({ step }: { step: CodingJobStep }) {
  const icon = STEP_DONE.has(step.status)
    ? "check"
    : STEP_FAILED.has(step.status)
      ? "alert"
      : "clock";
  const output = step.output?.trim();
  const content = (
    <>
      <Icon
        name={icon}
        size="xs"
        className={cn("flex-none", STEP_FAILED.has(step.status) ? "text-warn" : "text-ink-3")}
      />
      <span className="flex-none font-medium">{stepWords(step.tool)}</span>
      {step.title && <span className="min-w-0 truncate text-ink-3">{step.title}</span>}
    </>
  );
  if (!output) {
    return <li className="flex min-w-0 items-center gap-1.5 text-meta text-ink-2">{content}</li>;
  }
  return (
    <li className="flex min-w-0 flex-col gap-1">
      <div className="flex min-w-0 items-center gap-1.5 text-meta text-ink-2">{content}</div>
      <details className="ml-5 text-faint text-ink-3">
        <summary className="cursor-pointer select-none">Output</summary>
        <pre className="mt-1 mb-0 max-h-48 overflow-auto rounded-md border border-hairline bg-paper-2 p-2 font-mono text-faint whitespace-pre-wrap text-ink-2">
          {output}
        </pre>
      </details>
    </li>
  );
}
