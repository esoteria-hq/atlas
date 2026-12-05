// Every string the board prints (FIX-SPEC-AREAS 8.1), word for word, each once. The shelves' labels,
// their ends, and the words on each tile. A person's, an app's and a meeting's words are their own
// pages' (the Rolodex, Connectors, the Calendar) and are called there, not written here.

/** The shelves' labels (8.1). */
export const SHELF = {
  routines: "Routines",
  underWay: "Under way",
  campaigns: "Campaigns",
  lists: "Lists",
  people: "People",
  deals: "Deals",
  made: "Made",
  goingOut: "Going out",
  reads: "Reads",
  channels: "Channels",
  money: "Money",
  moneyApps: "Money apps",
  today: "Today",
  open: "Open",
  vendors: "Vendors",
} as const;

/** A shelf's end (A-R15): the rest, then back to one row. */
export const allOf = (n: number) => `All ${n}`;
export const FEWER = "Fewer";

/** The most of what was said a running start shows when no starter names it. */
export const SAID_MOST = 60;

/** The campaign tile (4.2, 8.1). */
export const CAMPAIGN = {
  people: "People",
  sent: "Sent",
  replied: "Replied",
  paused: "Paused",
  stopped: "Atlas is stopped on this campaign",
} as const;
export const campaignCaption = (sent: number, replied: number) =>
  `${sent} sent · ${replied} replied`;

/** The list tile and the list view: `N rows`, `N+ rows` when the sheet was cut. */
export const rowsWords = (n: number, more = false) => `${n}${more ? "+" : ""} rows`;

/** The read tile: unread. */
export const NEW = "New";

/** The figure tile (4.2, 8.1). */
export const FIGURE = {
  inPlay: "in play",
  realized: "realized this month",
} as const;

/** Finance's money picture: its four figures, when they were read and from where, the user's
 * refresh, and an app that didn't answer. */
export const PICTURE = {
  cash: "Cash",
  owed_to_you: "Owed to you",
  overdue: "Overdue",
  spent_this_month: "Spent this month",
  none: "None",
  reading: "reading",
  read: (time: string, apps: readonly string[]) => `Read ${time} from ${andList(apps)}`,
  again: "Read again",
  readingAgain: "Reading…",
  failed: (apps: readonly string[]) =>
    `${andList(apps)} didn't answer, so ${apps.length === 1 ? "its" : "their"} figures are left out.`,
} as const;

/** `Stripe`, `Stripe and QuickBooks`, `Stripe, QuickBooks and Xero`. */
function andList(names: readonly string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** A meeting's brief, once it is a document. */
export const BRIEF_READY = "Brief ready";

/** The list view (6, 8.1), built from a fixture until areas ask 4 (V66). */
export const LIST_VIEW = {
  waiting: "Waiting on your yes",
  filled: (filled: number, total: number) => `${filled} of ${total} filled`,
  filling: "Filling in",
  signal: "Signal",
  say: "Say what to change",
} as const;

/** `Tried Apollo`, `Tried Apollo, then Hunter`, and on with `then` for each source after. */
export function triedWords(names: readonly string[]): string | null {
  const [first, ...rest] = names;
  if (!first) return null;
  return [`Tried ${first}`, ...rest.map((name) => `then ${name}`)].join(", ");
}

/** A person tile's foot, in the Rolodex's words: its `You owe` tab, and who wrote last. */
export const PERSON = {
  waiting: "Waiting on you",
  owe: (n: number) => `You owe ${n === 1 ? "1 thing" : `${n} things`}`,
} as const;

/** Sales' Deals table: its columns, a deal gone quiet, its close date and its last touch. A stage
 * is the Rolodex's own word (`stageWord`). */
export const DEALS = {
  deal: "Deal",
  stage: "Stage",
  value: "Value",
  lastTouch: "Last touch",
  quiet: "Gone quiet",
  closes: (day: string) => `Closes ${day}`,
  closed: (day: string) => `Was due to close ${day}`,
  daysAgo: (days: number) => `${days} days ago`,
  never: "Never",
} as const;

/** Operations' `Open` (round 6's rows, kept): whose move it is and when Atlas looks again. */
export type Whose = "user" | "other" | "atlas" | "nobody";
export function whoseMove(whose: Whose, who?: string | null): string {
  if (whose === "user") return "Your move";
  if (whose === "atlas") return "Atlas's move";
  if (whose === "nobody") return "Waiting";
  return who ? `${who}'s move` : "Their move";
}
export const openLine = (whose: Whose, who: string | null | undefined, when: string) =>
  `${whoseMove(whose, who)} · Atlas looks again ${when}`;

/** A routine added here (A-R29): when it runs next, in the Routines page's words. */
export const ROUTINE = {
  next: (when: string) => `next ${when}`,
} as const;

/** The next meeting's one key (A-R57): the Calendar's own word for joining. */
export const JOIN = "Join";

/** The running tile's count, when the engine sends one (A-R34): `12 of 40`. */
export const doneOf = (done: number, total: number) => `${done} of ${total}`;
