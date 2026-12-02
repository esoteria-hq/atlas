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

/** The running tile (4.2). */
export const RUNNING = "Atlas is on it.";
/** The most of what was said a running tile shows when no starter names it. */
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

/** The app tile's raised caption. */
export const READS_THIS = "Atlas reads this";

/** The figure tile (4.2, 8.1). */
export const FIGURE = {
  inPlay: "in play",
  realized: "realized this month",
  owed: "Owed to you",
  due: "Due from you",
  cash: "Cash",
  asOf: (time: string) => `as of ${time}`,
} as const;

/** The meeting tile's foot when its brief is a document. */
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

/** The routine tile (A-R29): when it runs next, in the Routines page's words, and this week's runs. */
export const ROUTINE = {
  next: (when: string) => `next ${when}`,
  runs: (n: number) => `${n} ${n === 1 ? "run" : "runs"} this week`,
} as const;

/** The meeting tile's one key (A-R57): the Calendar's own word for joining. */
export const JOIN = "Join";

/** The running tile's count, when the engine sends one (A-R34): `12 of 40`. */
export const doneOf = (done: number, total: number) => `${done} of ${total}`;
