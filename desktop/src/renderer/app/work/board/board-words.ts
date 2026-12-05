// Every string the board prints, word for word, each once.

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

export const allOf = (n: number) => `All ${n}`;
export const FEWER = "Fewer";

export const RUNNING = "Atlas is on it.";
/** The most characters of what was said a running tile shows when no starter names it. */
export const SAID_MOST = 60;

export const CAMPAIGN = {
  people: "People",
  sent: "Sent",
  replied: "Replied",
  paused: "Paused",
  stopped: "Atlas is stopped on this campaign",
} as const;
export const campaignCaption = (sent: number, replied: number) =>
  `${sent} sent · ${replied} replied`;

/** `N rows`, or `N+ rows` when the sheet was cut. */
export const rowsWords = (n: number, more = false) => `${n}${more ? "+" : ""} rows`;

export const NEW = "New";

export const READS_THIS = "Atlas reads this";

export const FIGURE = {
  inPlay: "in play",
  realized: "realized this month",
  owed: "Owed to you",
  due: "Due from you",
  cash: "Cash",
  asOf: (time: string) => `as of ${time}`,
} as const;

export const BRIEF_READY = "Brief ready";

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

export const PERSON = {
  waiting: "Waiting on you",
  owe: (n: number) => `You owe ${n === 1 ? "1 thing" : `${n} things`}`,
} as const;

export type Whose = "user" | "other" | "atlas" | "nobody";
export function whoseMove(whose: Whose, who?: string | null): string {
  if (whose === "user") return "Your move";
  if (whose === "atlas") return "Atlas's move";
  if (whose === "nobody") return "Waiting";
  return who ? `${who}'s move` : "Their move";
}
export const openLine = (whose: Whose, who: string | null | undefined, when: string) =>
  `${whoseMove(whose, who)} · Atlas looks again ${when}`;

export const ROUTINE = {
  next: (when: string) => `next ${when}`,
  runs: (n: number) => `${n} ${n === 1 ? "run" : "runs"} this week`,
} as const;

export const JOIN = "Join";

export const doneOf = (done: number, total: number) => `${done} of ${total}`;
