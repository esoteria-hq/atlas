// Every string an area page prints, word for word, each once.
import { waitingWords } from "../needs/NeedsLine";
import { andList } from "../rolodex";
import type { Area, AreaId } from "./areas";
import { bookWord } from "../../lib/words";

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
  const second = actsThisWeek > 0 ? `${actsThisWeek} done this week` : null;
  const said = [first, second].filter((line): line is string => line !== null);
  return said.length ? said : [NOTHING_HERE];
}

/** An area's page with nothing on it at all: what it says, and the one thing to ask there. */
export const emptyArea = (area: Pick<Area, "label">) => `Nothing in ${area.label} yet`;
export const ASK_WHAT = "Ask what Atlas can do here";
export const askWhat = (area: Pick<Area, "label">) =>
  `What can you do for my ${area.label.toLowerCase()} work, and what do you need from me to start?`;

export const NOTHING_HERE = "Atlas has nothing to show here yet.";

export const SECTION = {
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

export const GALLERY_NAME = "What Atlas does here";
export const PIN = "Pin";
export const UNPIN = "Unpin";
export const PINNED = "Pinned";
export const lastMade = (date: string) => ` · last made ${date}`;
export const waitOnYou = (names: readonly string[]) =>
  `${andList(names)} ${names.length === 1 ? "waits" : "wait"} on you`;
export const forMeeting = (title: string) => `For ${title}`;
export const CONNECT = "Connect";
export const connectApp = (name: string) => `Connect ${name}`;
export const allOf = (n: number) => `All ${n}`;
export const SHOW_FEWER = "Show fewer";
export const appsFor = (area: Pick<Area, "label">) => `Apps for ${area.label}`;

export const ALL = "All";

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
  asks: "Ask about your work",
  areas: "Areas",
  makeAbout: "Decks, documents, sheets, pictures, and tools across all areas.",
  open: "Open",
  onIt: "Atlas is on it",
  failed: "its work",
} as const;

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

/** What waits on the user, in Needs you's own words, and what Atlas did this week; null when both
 * are none, so neither says there is nothing. */
export function areaStatus(
  waits: { stops: number; all: number; news?: number },
  did: number,
): string | null {
  const said = [waitingWords(waits), did > 0 ? `${did} done this week` : null];
  return said.filter(Boolean).join(" · ") || null;
}

/** What a figure of money means, after it: made or kept this month, else what still could be. */
export const moneyMeans = (book: "grow" | "save", realized: boolean): string =>
  `${bookWord(book, realized)}${realized ? " this month" : ""}`;

/** The key that lets a start go from the box. */
export const letGoOf = (title: string) => `Not “${title}”`;

/** An area card's key to its page. */
export const openArea = (area: Pick<Area, "label">) => `Open ${area.label}`;
/** A row of the Work page's `Needs you`: the area it belongs to, then its own line. */
export const inArea = (area: Pick<Area, "label">, line: string | null | undefined) =>
  line ? `${area.label} · ${line}` : area.label;
