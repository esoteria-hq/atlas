// Every string an area page prints (FIX-SPEC-R6 S5 to S10, S17), word for word, each once. The
// account says "here", once (R162): the title above already names the area. It never says Atlas
// hasn't worked somewhere: before the engine files work by area (an engine ask, V29) the app cannot
// know that. It prints no price, multiple of a price, share of Atlas used, or time saved.
import { andList } from "../rolodex";
import type { Area, AreaId } from "./areas";

const things = (n: number) => (n === 1 ? "1 thing" : `${n} things`);

/** The account (S5): up to two sentences, from what stops Atlas, what waits on a yes, and what it
 * did this week; with none of them, the one line that can never be false. With `Needs you` drawn
 * on the page (A-R68) the first is not said: the label under the box says it. */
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

/** The sections, in the page's order (R159; FIX-SPEC-AREAS A-R1 and 8.1). */
export const SECTION = {
  needs: "Needs you",
  noticed: "Atlas noticed",
  start: "Start something",
  done: "Done",
} as const;

/** The area box (FIX-SPEC-AREAS 4.1, 8.1): each area's grey words, word for word. */
export const BOX_PLACEHOLDER: Readonly<Record<string, string>> = {
  sales: "Ask about a deal, a buyer or who to reach",
  marketing: "Ask for a plan, an ad or what competitors changed",
  finance: "Ask about cash, spend or an invoice",
  operations: "Ask for a time, a vendor check or what's still open",
};
export const BOX_OFFLINE = "Atlas can't start anything until it's back.";
export const ANYTHING = "Anything";
export const START_KEY_NAME = "What to start";
/** An unfinished starter's words as the box's grey words: `Find me …`. */
export const starterPlaceholder = (say: string) => `${say.trimEnd()} …`;

/** `Start something` (FIX-SPEC-AREAS 4.3, 8.1). */
export const TABS_NAME = "Which starts to show";
export const MORE_KINDS = "More kinds";
export const GALLERY_NAME = "What Atlas does here";
export const ALL_KINDS = "All";
export const PIN = "Pin";
export const UNPIN = "Unpin";
export const PINNED = "Pinned";
export const lastMade = (date: string) => ` · last made ${date}`;
/** A start's line naming its subject (ESO-168): the people who wait on the user, or its meeting. */
export const waitOnYou = (names: readonly string[]) =>
  `${andList(names)} ${names.length === 1 ? "waits" : "wait"} on you`;
export const forMeeting = (title: string) => `For ${title}`;
/** A not-connected app's invitation: the tile is the key, this word says what it does (ESO-170). */
export const CONNECT = "Connect";
export const allOf = (n: number) => `All ${n}`;

/** `Tune` (FIX-SPEC-AREAS 4.4; built, drawn only when areas ask 9 (V68) answers). */
export const TUNE = {
  key: "Tune",
  heading: "What to bring you here",
  placeholder: "Tell Atlas what to bring you here",
  cancel: "Cancel",
  save: "Save",
} as const;

export const ALL_DONE = "All";

/** The opening's card (S6). */
export const NOT_NOW = "Not now";
export const ADD_ROUTINE = "Add routine";

/** A starter (S6). */
export const START = "Start";
export const needsApp = (name: string) => `Needs ${name}`;

/** Every state (S17). */
export const FIRST_RUN = "Connect your email and Atlas starts looking.";
/** What a failed read of an area's work says: "its sales work". */
export const workOf = (area: Pick<Area, "label">) => `its ${area.label.toLowerCase()} work`;
/** The More page's. */
export const ALL_WORK = "its work";

/** The Work page: every business area on one page, reached by the rail's Work row. */
export const WORK = {
  title: "Work",
  about:
    "What Atlas does for your business, in four areas. Each area watches its own apps, brings you what needs a yes, and has ready-made starts for its work.",
  box: "Ask about a deal, a campaign, cash or what's still open",
  boxName: "Ask Atlas about your work",
  areas: "Areas",
  start: "Start",
  onIt: "Atlas is on it",
  failed: "its work",
} as const;

/** What each area does, one fixed sentence on its card. */
export const AREA_ABOUT: Readonly<Partial<Record<AreaId, string>>> = {
  sales:
    "Finds people to sell to, writes your outreach, keeps deals moving and gets you ready for every call.",
  marketing:
    "Plans campaigns, writes ads and newsletters, and watches competitors and which posts work.",
  finance:
    "Watches cash and spend, chases unpaid invoices, matches payments and explains why a number moved.",
  operations:
    "Finds meeting times, compares vendors, tracks what's still open and runs the team's routine work.",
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
