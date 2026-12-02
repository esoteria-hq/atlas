// What the step line says about each of Atlas's tool steps, in the engine's words for it
// (`atlas.tools.step_words`, never the tool's name): what it does while it runs (and, while it
// waits on a busy provider, on whom, why and about how long), how it went once done, "Failed: …"
// when it didn't work.
import type { ProviderWait } from "../../../contract/generated";
import type { ToolStep } from "../../store/chat";

/** What a step looks like on the line: running now, done, failed, or unfinished (left running when
 * its reply ended). */
export type StepState = "now" | "done" | "failed" | "unfinished";

export interface StepView {
  key: string;
  state: StepState;
  text: string;
  /** The busy provider a running step waits on, in words; absent while it waits on nothing. */
  wait?: string;
  /** When it finished, or started while running, in Unix seconds. */
  at?: number | null;
  /** Atlas keeping its own place (its to-do list, its Notepad, finding its tools): never the
   * line's headline. */
  chore?: boolean;
  /** While Atlas thinks before acting: when it began, in milliseconds on this computer's clock,
   * so the line says for how long. */
  thinkingSince?: number;
}

/** The file tools on Atlas's Notepad, whose path starts `notepad/`
 * (docs/adr/2026-10-14-the-notepad-lives-on-the-server.md). */
const NOTEPAD_TOOLS = new Set([
  "WriteFile",
  "EditFile",
  "SearchFiles",
  "Read",
  // Their names before the rename, in a chat from before it.
  "write_file",
  "patch",
  "search_files",
]);

/** Keeping its to-do list and finding the tool for a job, by its name now or, in a chat from
 * before the rename, its old one. */
const CHORES = new Set(["TodoWrite", "todo_list", "GetDynamicTools", "tool_search"]);

/** Whether the step only keeps Atlas's own place: its to-do list, its Notepad, or finding the
 * tool for a job. Live 2026-10-20 the line above a reply read "To-do list retained. 21 steps",
 * and another "Looked for the right way to do this". */
export function isChore(step: ToolStep): boolean {
  if (CHORES.has(step.name)) return true;
  const path = step.arguments["path"];
  return NOTEPAD_TOOLS.has(step.name) && typeof path === "string" && /^\/?notepad\//.test(path);
}

/** Shown while Atlas reads the rep's words before it acts or writes. */
export const READING: StepView = { key: "reading", state: "now", text: "Reading your ask." };

/** Shown while Atlas thinks between steps: it read the ask already (live 2026-10-20 a routine
 * request read "Reading your ask." through minutes of steps). What it is thinking about takes
 * its place once the engine says (`reasoning.thought`). */
export const NEXT_STEP: StepView = { ...READING, text: "Working out the next step." };

export function stepView(step: ToolStep, replyEnded: boolean): StepView {
  const chore = isChore(step);
  const view = { ...stepWords(step, replyEnded), at: step.at, chore };
  // A chore's tool message ("To-do list retained.") isn't the rep's: it says what Atlas did.
  return chore && view.state === "done" ? { ...view, text: step.did } : view;
}

function stepWords(step: ToolStep, replyEnded: boolean): StepView {
  const { doing } = step;
  if (step.state === "running") {
    if (replyEnded) return { key: step.callId, state: "unfinished", text: doing };
    const now: StepView = { key: step.callId, state: "now", text: doing };
    return step.waiting ? { ...now, wait: describeWait(step.waiting) } : now;
  }
  if (step.state === "failed")
    return {
      key: step.callId,
      state: "failed",
      text: [`Failed: ${doing}.`, step.summary].filter(Boolean).join(" "),
    };
  const done: StepView = { key: step.callId, state: "done", text: step.summary || step.did };
  return done;
}

/** What a step says while Atlas waits on a busy provider: "Waiting on Slack: it limits how often
 * Atlas may read (about a minute)". */
export function describeWait({ provider, reason, seconds, permission }: ProviderWait): string {
  // A Mac tool waiting for the user to let Atlas in: Grok Bot's words, its card says the rest.
  if (permission) return `Waiting for permission on ${permission.device_name}`;
  return `Waiting on ${provider}: ${reason} (${aboutHowLong(seconds)})`;
}

/** A wait's length as the rep hears it: roughly, since the provider may answer sooner. */
function aboutHowLong(seconds: number): string {
  if (seconds < 10) return "a few seconds";
  if (seconds < 50) return `about ${Math.round(seconds / 10) * 10} seconds`;
  if (seconds < 90) return "about a minute";
  return `about ${Math.round(seconds / 60)} minutes`;
}
