// What the step line says about each tool step, in the engine's words (`atlas.tools.step_words`).
import type { ProviderWait } from "../../../contract/generated";
import type { Reply, ToolStep } from "../../store/chat";

/** `unfinished`: left running when its reply ended. */
export type StepState = "now" | "done" | "failed" | "unfinished";

export interface StepView {
  key: string;
  state: StepState;
  text: string;
  /** The busy provider a running step waits on, in words; absent while it waits on nothing. */
  wait?: string;
  /** When it finished, or started while running, in Unix seconds. */
  at?: number | null;
  /** Atlas keeping its own place (to-do list, Notepad, finding tools): never the headline. */
  chore?: boolean;
  /** While Atlas thinks before acting: when it began, in ms on this computer's clock. */
  thinkingSince?: number;
}

/** File tools on the Notepad (docs/adr/2026-10-14-the-notepad-lives-on-the-server.md). */
const NOTEPAD_TOOLS = new Set(["WriteFile", "EditFile", "SearchFiles", "Read"]);

const CHORES = new Set(["TodoWrite", "GetDynamicTools"]);

export function isChore(step: ToolStep): boolean {
  if (CHORES.has(step.name)) return true;
  const path = step.arguments["path"];
  return NOTEPAD_TOOLS.has(step.name) && typeof path === "string" && /^\/?notepad\//.test(path);
}

export const READING: StepView = { key: "reading", state: "now", text: "Reading your ask." };

export const NEXT_STEP: StepView = { ...READING, text: "Working out the next step." };

export function stepView(step: ToolStep, replyEnded: boolean): StepView {
  const chore = isChore(step);
  const view = { ...stepWords(step, replyEnded), at: step.at, chore };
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

export function describeWait({ provider, reason, seconds, permission }: ProviderWait): string {
  if (permission) return `Waiting for permission on ${permission.device_name}`;
  return `Waiting on ${provider}: ${reason} (${aboutHowLong(seconds)})`;
}

function aboutHowLong(seconds: number): string {
  if (seconds < 10) return "a few seconds";
  if (seconds < 50) return `about ${Math.round(seconds / 10) * 10} seconds`;
  if (seconds < 90) return "about a minute";
  return `about ${Math.round(seconds / 60)} minutes`;
}

/** How many of a reply's steps have ended, one way or the other. */
export const stepsDone = (reply: Pick<Reply, "parts">): number =>
  reply.parts.filter((part) => part.kind === "tool" && part.state !== "running").length;
