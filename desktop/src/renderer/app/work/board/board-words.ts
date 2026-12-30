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
  open: "Still open",
  vendors: "Vendors",
} as const;

/** The page that has all of a stretch's things. */
export const ALL_IN = { today: "Calendar", routines: "All routines" } as const;

export const ALL = "All";
export const allOf = (n: number) => `All ${n}`;
export const FEWER = "Fewer";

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

/** `N rows`, or `N+ rows` when the sheet was cut. */
export const rowsWords = (n: number, more = false) => `${n}${more ? "+" : ""} rows`;

export const NEW = "New";
export const DOWNLOAD = "Download";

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
  cut: (apps: readonly string[]) =>
    `Owed and overdue count only the newest 1,000 unpaid invoices from ${andList(apps)}.`,
} as const;

/** `Stripe`, `Stripe and QuickBooks`, `Stripe, QuickBooks and Xero`. */
function andList(names: readonly string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** A meeting's brief, once it is a document. */
export const BRIEF_READY = "Brief ready";

/** The list view (6, 8.1) and a list's tile: its columns by the engine's ids, how full one Atlas
 * fills is, and the one it fills now. */
export const LIST_VIEW = {
  waiting: "Waiting on your yes",
  filled: (filled: number, total: number) => `${filled} of ${total} filled`,
  filling: "Filling in",
  what: "this list's rows",
  columns: {
    name: "Name",
    title: "Title",
    company: "Company",
    place: "Place",
    email: "Work email",
    phone: "Phone",
    signal: "Signal",
  },
} as const;

/** Asking Atlas about someone from their card, in People's words. */
export const PERSON = {
  ask: (what: string, name: string, path: string) => `${what} (${name}, People page ${path})`,
  asked:
    "Atlas is on it. A message it drafts waits in Needs you unless one of your rules lets it go.",
} as const;

/** Sales' deals by stage: a deal gone quiet, its close date and its last touch, and what asking
 * Atlas to move one says. A stage is the Rolodex's own word (`stageWord`). */
export const DEALS = {
  lastTouch: "Last touch",
  quiet: "Gone quiet",
  quietFor: (days: number) => `Quiet ${days} days`,
  closes: (day: string) => `Closes ${day}`,
  closed: (day: string) => `Was due to close ${day}`,
  daysAgo: (days: number) => `${days} days ago`,
  never: "Never",
  moveTo: "Move to",
  move: (company: string) => `Move ${company}`,
  asking: "Moving",
  moved: (company: string, stage: string) => `${company} goes to ${stage}`,
  undo: (company: string) => `Move ${company}`,
  ask: (deal: string, company: string, stage: string) =>
    `Move the ${company} deal “${deal}” to the ${stage} stage, in my CRM if it is there and on its page.`,
  asked: (company: string, stage: string) =>
    `Atlas is moving ${company} to ${stage}. A change that needs your yes waits in Needs you.`,
} as const;

/** Operations' `Still open` table: its columns, whose move each item waits on, how long it has
 * been open, when it is due and when Atlas looks at it again. */
export const OPEN = {
  what: "What",
  waitingOn: "Waiting on",
  since: "Since",
  due: "Due",
  you: "You",
  atlas: "Atlas",
  them: "Them",
  nobody: "No one",
  today: "Today",
  days: (n: number) => (n === 1 ? "1 day" : `${n} days`),
  lookAgain: (when: string) => `Atlas looks again ${when}`,
  wasDue: (day: string) => `Was due ${day}`,
} as const;

/** A routine added here: when it runs next, in the Routines page's words. */
export const ROUTINE = {
  next: (when: string) => `Next ${when}`,
} as const;

/** The next meeting's one key: the Calendar's own word for joining. */
export const JOIN = "Join";

export const doneOf = (done: number, total: number) => `${done} of ${total}`;
