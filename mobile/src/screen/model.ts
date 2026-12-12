import type {
  ComputerLifecycle,
  HistoryPart,
  ScreenEnding,
  ScreenStateResult,
  ScreenStepEnding,
} from "../../../desktop/src/contract/generated";
import type { FromViewer } from "../../../desktop/src/renderer/app/screen/page-frames";
import { onPicture } from "../../../desktop/src/renderer/app/screen/page-input";

export type Target = { session_id: string; task_id: string | null };
export type Size = { width: number; height: number };
export type Shown = Size & { seq: number };

export function aim(target: Target, state: ScreenStateResult): Target {
  const task = state.task_id;
  if (task && target.task_id && task !== target.task_id)
    throw new Error(
      "A different task has this screen. Return to the chat to open it.",
    );
  return { ...target, task_id: task ?? target.task_id };
}
export function handBack(
  target: Target,
  ask: string | null,
  ending: ScreenStepEnding,
) {
  return { ...target, ...(ask ? { ask } : {}), ending, continue_session: true };
}
export function requestOf(parts: HistoryPart[], endings: ScreenEnding[]) {
  const latest = parts
    .slice()
    .reverse()
    .find((p) => p.kind === "screen_request");
  if (!latest || endings.some((e) => e.ask === latest.tool_call_id)) return;
  return latest;
}
export function canType(state: ScreenStateResult) {
  return (
    state.browser === "atlas_chrome" &&
    state.holder === "rep" &&
    !state.shown &&
    (!state.computer || state.computer.lifecycle === "ready")
  );
}
const stages: Record<ComputerLifecycle, string> = {
  sleeping: "Sleeping",
  starting: "Starting",
  updating: "Updating",
  recovering: "Recovering",
  ready: "Awake",
  out_of_hours: "Out of hours",
  unavailable: "Unavailable",
};
export const stage = (state: ComputerLifecycle) => stages[state];

export function viewport(size: Size, scale: number): FromViewer {
  const side = (n: number) => Math.min(16384, Math.max(1, Math.round(n)));
  return {
    type: "view",
    keys: "mac",
    width: side(size.width),
    height: side(size.height),
    scale: Math.min(16, Math.max(0.5, scale)),
  };
}

export function tap(
  box: Size,
  image: Shown,
  x: number,
  y: number,
  scroll = 0,
): Extract<FromViewer, { type: "pointer" }>[] {
  const position = onPicture({ ...box, left: 0, top: 0 }, image, x, y);
  if (!position) return [];
  const pointer = {
    type: "pointer" as const,
    seq: image.seq,
    ...position,
    modifiers: 0,
    dx: 0,
    dy: 0,
  };
  if (scroll)
    return [
      {
        ...pointer,
        action: "wheel",
        button: "none",
        clicks: 0,
        dy: (scroll * image.width) / box.width,
      },
    ];
  return (["down", "up"] as const).map((action) => ({
    ...pointer,
    action,
    button: "left",
    clicks: 1,
  }));
}

const keys = { Enter: 13, Tab: 9, Backspace: 8, Escape: 27 };
export function keyPress(key: keyof typeof keys): FromViewer[] {
  return (["down", "up"] as const).map((action) => ({
    type: "key",
    action,
    key,
    code: key,
    keyCode: keys[key],
    modifiers: 0,
    repeat: false,
    location: 0,
  }));
}

type ScreenTask = Pick<
  import("../../../desktop/src/contract/generated").TaskView,
  "session_id" | "id" | "parent_id" | "subagent_type"
>;
export async function browserOwner(
  task: ScreenTask,
  find: (id: string) => Promise<ScreenTask>,
) {
  const seen = new Set<string>();
  let owner = task;
  while (owner.subagent_type === "computerUse" && owner.parent_id) {
    if (seen.has(owner.id))
      throw new Error("Couldn’t locate this task’s screen.");
    seen.add(owner.id);
    owner = await find(owner.parent_id);
  }
  return owner;
}
export function origin(url: string) {
  try {
    const site = new URL(url);
    if (site.protocol === "https:" || site.protocol === "http:")
      return site.origin;
  } catch {}
  return null;
}
