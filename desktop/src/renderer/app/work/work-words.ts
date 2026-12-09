// Every string an area page prints, word for word, each once.
import { andList } from "../rolodex";
import type { Area, AreaId } from "./areas";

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
  chats: "Chats",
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
export const SHOW_FEWER = "Show fewer";
export const appsFor = (area: Pick<Area, "label">) => `Apps for ${area.label}`;

export const ALL_DONE = "All";

export const NOT_NOW = "Not now";
export const ADD_ROUTINE = "Add routine";

export const START = "Start";
export const needsApp = (name: string) => `Needs ${name}`;

export const FIRST_RUN = "Connect your email and Atlas starts looking.";
export const workOf = (area: Pick<Area, "label">) => `its ${area.label.toLowerCase()} work`;

/** The Work page: every business area on one page, reached by the rail's Work row. */
export const WORK = {
  title: "Work",
  about: "Sales, marketing, finance, and operations in one place.",
  box: "Ask about a deal, a campaign, cash or what's still open",
  boxName: "Ask Atlas about your work",
  areas: "Areas",
  studio: "Studio",
  makeAbout: "Decks, documents, sheets, pictures, and tools across all areas.",
  open: "Open",
  onIt: "Atlas is on it",
  failed: "its work",
} as const;

export const makePieces = (n: number) =>
  n === 1 ? "1 piece made across Work" : `${n} pieces made across Work`;

/** Concise one-line subtitle for each area, shared by WorkOverview and WorkPage. */
export const AREA_SUBTITLE: Readonly<Partial<Record<AreaId, string>>> = {
  sales: "Deals, outreach, and buyer follow-ups.",
  marketing: "Plans, content, and competitor reads.",
  finance: "Cash forecast, spend tracking, and books.",
  operations: "Open items, vendors, scheduling, and routines.",
};

/** Day-one guidance under NOTHING_HERE explaining what automatically collects in each area. */
export const AREA_GUIDE: Readonly<Partial<Record<AreaId, string>>> = {
  sales: "Approvals, buyer follow-ups, call briefs, and chats filed under Sales collect here.",
  marketing:
    "Campaign drafts, competitor briefs, publishing approvals, and chats filed under Marketing collect here.",
  finance:
    "Cash forecasts, spend reads, invoice checks, and chats filed under Finance collect here.",
  operations:
    "Open items, vendor checks, scheduled routines, and chats filed under Operations collect here.",
};

const need = (n: number) => (n === 1 ? "1 needs you" : `${n} need you`);

/** Under an area's name on its card: what needs the user there and what Atlas did this week;
 * null when both are none, so the card never says there is nothing. */
export function areaStatus(needs: number, did: number): string | null {
  const said = [needs > 0 ? need(needs) : null, did > 0 ? `${did} done this week` : null];
  return said.filter(Boolean).join(" · ") || null;
}

/** Under the Work page's title: the same, across the areas. */
export function workStatus(needs: number, did: number): string | null {
  const said = [
    needs > 0 ? `${things(needs)} ${needs === 1 ? "needs" : "need"} you` : null,
    did > 0 ? `Atlas did ${things(did)} across Work this week` : null,
  ];
  return said.filter(Boolean).join(" · ") || null;
}

/** An area card's key to its page. */
export const openArea = (area: Pick<Area, "label">) => `Open ${area.label}`;
/** A row of the Work page's `Needs you`: the area it belongs to, then its own line. */
export const inArea = (area: Pick<Area, "label">, line: string | null | undefined) =>
  line ? `${area.label} · ${line}` : area.label;

/** The rail's key that shows or hides the areas under Work. */
export const AREAS_KEY = "Show or hide the areas";
export const AREAS_GROUP = "Work areas";
