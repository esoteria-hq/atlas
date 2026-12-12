import { answerOf, type EngineClient } from "../engine";
import type {
  MemoryFile,
  MemoryMarker,
  MemoryLine,
  MemoryPoint,
  MemorySource,
  VoiceRefreshStatus,
} from "../../../desktop/src/contract/generated";

export const titles = {
  overview: "What Atlas knows",
  about: "About you",
  context: "Context",
  facts: "Facts",
  selling: "How you sell",
  preferences: "Preferences",
  voice: "Your voice",
  recent: "Recently learned",
  archive: "Archived memory",
  briefs: "Your briefs",
  markers: "Don’t relearn",
};
export type Group = keyof typeof titles;
const aliases: Record<string, Group> = {
  you: "about",
  business: "facts",
  sell: "selling",
  learned: "recent",
  archived: "archive",
};
export function group(tab?: string): Group {
  if (tab && Object.hasOwn(titles, tab)) return tab as Group;
  return tab && Object.hasOwn(aliases, tab) ? aliases[tab] : "overview";
}

export const places: Record<MemoryFile, Group> = {
  about: "about",
  context: "context",
  preferences: "preferences",
  voice: "voice",
  business: "facts",
};
export const keys = Object.keys(places) as MemoryFile[];
export const markerText = (marker: MemoryMarker) =>
  marker.topics?.join(", ") || marker.topic;
export const date = (at: number | null) =>
  at === null
    ? ""
    : new Date(at * 1000).toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
      });
function cite(source: MemorySource | null, at: number | null) {
  const from =
    source &&
    {
      email: "Email",
      slack: "Slack",
      glance: source.computer || "Computer",
      chat: "Chat",
      told: "You told Atlas",
      corrected: "You corrected this",
      kept: "You kept this",
    }[source.kind];
  return [from, source?.channel || source?.to, source?.title, date(at)]
    .filter(Boolean)
    .join(" · ");
}

export type Item = {
  text: string;
  shown: string;
  initial: string;
  detail?: string;
  target:
    | { kind: "point"; point: MemoryPoint }
    | { kind: "file"; file: MemoryFile }
    | { kind: "archive"; undo: string }
    | { kind: "selling"; key: string }
    | { kind: "learned" };
};

export const pointItem = (point: MemoryPoint): Item => ({
  text: point.text,
  shown: point.shown,
  initial: point.raw ?? point.shown,
  detail: cite(point.source, point.at),
  target: { kind: "point", point },
});
export const fileItem = (file: MemoryFile, line: MemoryLine): Item => ({
  text: line.text,
  shown: line.shown,
  initial: line.shown,
  detail: cite(line.source, line.at),
  target: { kind: "file", file },
});
export function canForget({ target }: Item) {
  switch (target.kind) {
    case "point":
      return ["about", "context", "preference", "business", "selling"].includes(
        target.point.kind,
      );
    case "file":
      return target.file !== "voice";
    case "archive":
    case "learned":
      return true;
    case "selling":
      return false;
  }
}
export function forgetWords(item: Item) {
  if (!canForget(item) || !item.text.trim())
    throw new Error("This line can’t be forgotten everywhere.");
  return item.text;
}

export type Change =
  | { type: "add"; file: MemoryFile; text: string }
  | { type: "edit"; item: Item; text: string }
  | { type: "forget" | "remove"; item: Item }
  | { type: "restore"; undo: string }
  | { type: "unmark"; id: number }
  | { type: "keep" | "dismiss"; key: string }
  | { type: "refresh" };
export type Result = {
  message: string;
  undo?: string | null;
  partial?: boolean;
};
const voice: Record<VoiceRefreshStatus, string> = {
  started: "Atlas is refreshing your voice from sent mail and edited drafts.",
  already_running: "Voice refresh is already running.",
  no_mail: "There’s no connected sent mail to read.",
  disabled: "Learning from mail is off.",
  held: "Voice refresh is on hold.",
};
export async function change(
  engine: Pick<EngineClient, "once">,
  action: Change,
): Promise<Result> {
  switch (action.type) {
    case "add": {
      const { added } = answerOf(
        await engine.once("memory.add_line", {
          file: action.file,
          text: action.text.trim(),
        }),
      );
      return {
        message: added ? "Remembered." : "Atlas already remembers this.",
      };
    }
    case "edit": {
      const { target, text: line } = action.item;
      const text = action.text.trim();
      const message = "Memory updated.";
      if (target.kind === "point")
        answerOf(
          await engine.once("memory.edit", { id: target.point.id, text }),
        );
      else if (target.kind === "file")
        return {
          message,
          ...answerOf(
            await engine.once("memory.fix_line", {
              file: target.file,
              line,
              to: text,
            }),
          ),
        };
      else if (target.kind === "selling")
        answerOf(
          await engine.once("memory.save_selling", {
            key: target.key,
            value: text,
          }),
        );
      else throw new Error("This line can’t be edited.");
      return { message };
    }
    case "remove": {
      const { target, text } = action.item;
      const message = "Removed from memory.";
      if (target.kind === "point")
        return {
          message,
          ...answerOf(
            await engine.once("memory.remove", { id: target.point.id }),
          ),
        };
      if (target.kind === "file")
        return {
          message,
          ...answerOf(
            await engine.once("memory.remove_line", {
              file: target.file,
              text,
            }),
          ),
        };
      throw new Error("This line can’t be removed.");
    }
    case "restore":
      answerOf(await engine.once("memory.restore", { undo: action.undo }));
      return { message: "Restored." };
    case "forget": {
      const result = answerOf(
        await engine.once("memory.forget", { text: forgetWords(action.item) }),
      );
      return result.still_in.length
        ? {
            message:
              "Some copies remain in " +
              result.still_in.join(", ") +
              ". Try again in a moment.",
            partial: true,
          }
        : {
            message:
              "Forgotten everywhere. Atlas kept “" +
              markerText(result.marker) +
              "” under Don’t relearn.",
          };
    }
    case "unmark":
      answerOf(await engine.once("memory.remove_marker", { id: action.id }));
      return { message: "Marker removed. Atlas may learn this topic again." };
    case "keep":
      answerOf(await engine.once("memory.keep_heard", { key: action.key }));
      return { message: "Kept in memory." };
    case "dismiss":
      answerOf(await engine.once("memory.dismiss_heard", { key: action.key }));
      return { message: "Dismissed." };
    case "refresh":
      return {
        message:
          voice[answerOf(await engine.once("memory.refresh_voice", {})).status],
      };
  }
}
