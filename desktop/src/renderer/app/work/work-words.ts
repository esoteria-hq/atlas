// Every string an area page prints, word for word, each once.
import { andList } from "../rolodex";
import type { Area } from "./areas";

const things = (n: number) => (n === 1 ? "1 thing" : `${n} things`);

export function accountSentences({
  stopped,
  ready,
  actsThisWeek,
  needsShown = false,
}: {
  stopped: number;
  ready: number;
  actsThisWeek: number;
  needsShown?: boolean;
}): string[] {
  const first = needsShown
    ? null
    : stopped > 0
      ? `Atlas is stopped on ${things(stopped)} here.`
      : ready > 0
        ? `Atlas has ${things(ready)} here ready for your yes.`
        : null;
  const second =
    actsThisWeek > 0
      ? first
        ? `It did ${things(actsThisWeek)} this week.`
        : `Atlas did ${things(actsThisWeek)} here this week.`
      : null;
  const said = [first, second].filter((line): line is string => line !== null);
  return said.length ? said : [NOTHING_HERE];
}

export const NOTHING_HERE = "Atlas has nothing to show here yet.";

export const SECTION = {
  needs: "Needs you",
  noticed: "Atlas noticed",
  start: "Start something",
  done: "Done",
} as const;

export const BOX_PLACEHOLDER: Readonly<Record<string, string>> = {
  sales: "Ask about a deal, a buyer or who to reach",
  marketing: "Ask for a plan, an ad or what competitors changed",
  finance: "Ask about cash, spend or an invoice",
  operations: "Ask for a time, a vendor check or what's still open",
};
export const BOX_OFFLINE = "Atlas can't start anything until it's back.";
export const ANYTHING = "Anything";
export const START_KEY_NAME = "What to start";
export const starterPlaceholder = (say: string) => `${say.trimEnd()} …`;

export const TABS_NAME = "Which starts to show";
export const MORE_KINDS = "More kinds";
export const GALLERY_NAME = "What Atlas does here";
export const ALL_KINDS = "All";
export const PIN = "Pin";
export const UNPIN = "Unpin";
export const PINNED = "Pinned";
export const lastMade = (date: string) => ` · last made ${date}`;
export const waitOnYou = (names: readonly string[]) =>
  `${andList(names)} ${names.length === 1 ? "waits" : "wait"} on you`;
export const forMeeting = (title: string) => `For ${title}`;
export const CONNECT = "Connect";
export const allOf = (n: number) => `All ${n}`;

export const TUNE = {
  key: "Tune",
  heading: "What to bring you here",
  placeholder: "Tell Atlas what to bring you here",
  cancel: "Cancel",
  save: "Save",
} as const;

export const ALL_DONE = "All";

export const NOT_NOW = "Not now";
export const ADD_ROUTINE = "Add routine";

export const START = "Start";
export const needsApp = (name: string) => `Needs ${name}`;

export const FIRST_RUN = "Connect your email and Atlas starts looking.";
export const workOf = (area: Pick<Area, "label">) => `its ${area.label.toLowerCase()} work`;
export const ALL_WORK = "its work";
