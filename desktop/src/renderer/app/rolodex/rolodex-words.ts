// The Rolodex's own sentences: the first fill, what someone is to the user, last touch and intros.
import type {
  PageLink,
  ReachEntry,
  RolodexFillStopped,
  RolodexFirstFill,
  RolodexPageEntry,
} from "../../api/rolodex-pages";
import { toast } from "../../components/toast";
import { andList, dayLabel, dayWord, fmtAmount } from "./people-words";
import { isCold, tabOf } from "./rolodex-tabs";

export const OFF = "Atlas hasn't answered yet. Changes to your records wait until it's back.";

/** True while Atlas can't be reached, toasting that the change waits. */
export function waitsForAtlas(offline: boolean): boolean {
  if (offline) toast(OFF);
  return offline;
}

export function firstFillLine(
  fill: RolodexFirstFill,
  now: number,
  zone: string | undefined,
): string | null {
  if (!fill.begun || !fill.going_on) return null;
  const left = fill.people_left;
  if (left)
    return `Atlas is still building your People list: ${left} ${left === 1 ? "person" : "people"} left to read.`;
  const back = dayWord(fill.reached_back_to, now, zone);
  return back
    ? `Atlas is still building your People list: it has read back to ${back} so far.`
    : "Atlas is still building your People list from your mail, calendar and documents.";
}

export function stoppedLine(stop: RolodexFillStopped): string {
  const lost = stop.account ? `${stop.app} (${stop.account})` : stop.app;
  return `Atlas stopped building your People list when it lost access to ${lost}. Reconnect ${stop.app} to bring in the rest.`;
}

const WORDS: Record<string, string> = {
  clients: "Client",
  prospects: "Prospect",
  partners: "Partner",
  investors: "Investor",
  advisors: "Advisor",
  vendors: "Vendor",
  met: "Not sure yet",
  oneway: "No reply yet",
  pitches: "Pitch",
  setaside: "Personal",
  client: "Client",
  prospect: "Prospect",
  partner: "Partner",
  investor: "Investor",
  advisor: "Advisor",
  vendor: "Vendor",
  personal: "Personal",
  unsure: "Not sure yet",
};

export function kindWord(entry: RolodexPageEntry): string | null {
  if (entry.kind === "deal") return "Deal";
  if (entry.kind === "topic") return "Topic";
  const tab = tabOf(entry);
  if (tab === "colleagues") {
    const under = WORDS[entry.relationship ?? ""];
    return under ? `Colleague, ${under.toLowerCase()}` : "Colleague";
  }
  return WORDS[tab ?? entry.relationship ?? ""] ?? null;
}

export type StandingKind = "owes" | "reply" | "quiet" | "touch" | "never";
type Standable = Pick<
  RolodexPageEntry,
  "kind" | "user_owes" | "waiting_on_user" | "last_touch" | "tab" | "left_out"
>;

/** How long since the two were in touch: "Last in touch yesterday", "Quiet since Sep 20". */
function touchOf(
  entry: Standable,
  now: number,
  zone: string | undefined,
): { kind: StandingKind; words: string } {
  const day = dayWord(entry.last_touch, now, zone);
  if (!day) return { kind: "never", words: "No contact yet" };
  return isCold(entry, now, zone)
    ? { kind: "quiet", words: `Quiet since ${day}` }
    : { kind: "touch", words: `Last in touch ${day}` };
}

/** The one thing to know of how things stand with someone, the user's own move first, in the one
 * wording every page says it in; null for a page that is nobody's. `Standing` draws it. */
export function standingOf(
  entry: Standable,
  now: number,
  zone: string | undefined,
): { kind: StandingKind; words: string } | null {
  if (entry.kind !== "person") return null;
  if (entry.user_owes > 0)
    return {
      kind: "owes",
      words: `You owe ${entry.user_owes} ${entry.user_owes === 1 ? "thing" : "things"}`,
    };
  if (entry.waiting_on_user) return { kind: "reply", words: "Waiting for your reply" };
  return touchOf(entry, now, zone);
}

/** When the two were last in touch, whatever waits between them. */
export const touchWords = (entry: Standable, now: number, zone: string | undefined): string =>
  touchOf(entry, now, zone).words;

/** The newest day the page's touch lines name, as YYYY-MM-DD; null when it lists none. */
export function newestTouch(
  sections: readonly { heading: string; markdown: string }[],
): string | null {
  const days = sections
    .filter((section) => section.heading.toLowerCase().startsWith("touches"))
    .flatMap((section) => [...section.markdown.matchAll(/^\s*[-*] (\d{4}-\d{2}-\d{2}) · /gm)])
    .map((found) => found[1] ?? "")
    .filter(Boolean)
    .sort();
  return days.at(-1) ?? null;
}

export const dayOf = (day: string | null | undefined, now: number, zone: string | undefined) =>
  dayLabel(day, now, zone);

export const stageWord = (stage: string) => stage.charAt(0).toUpperCase() + stage.slice(1);

function whoIsIn(names: readonly string[]): string | null {
  if (names.length === 0) return null;
  if (names.length <= 3) return andList(names);
  return `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
}

export function rowLine(entry: RolodexPageEntry): string | null {
  if (entry.kind === "topic") return whoIsIn(entry.people.map(linkName));
  if (entry.kind === "company") return kindWord(entry);
  if (entry.kind === "deal") {
    if (!entry.deal) return entry.company_name;
    const { stage, amount, currency } = entry.deal;
    return [
      entry.company_name,
      stageWord(stage),
      amount !== null ? fmtAmount(amount, currency) : null,
    ]
      .filter(Boolean)
      .join(" · ");
  }
  return [entry.title, entry.company_name].filter(Boolean).join(", ") || null;
}

/** What they are to the user, in a line about them; nothing while Atlas doesn't know, since what
 * waits between them is said beside it. */
export function kindInLine(entry: RolodexPageEntry): string | null {
  const tab = tabOf(entry);
  return tab === "met" || tab === "oneway" ? null : kindWord(entry);
}

/** A card's line: a deal's stage and amount are drawn beside it, so only its company is said. */
export const cardLine = (entry: RolodexPageEntry): string | null =>
  entry.kind === "deal" ? entry.company_name : rowLine(entry);

export function linkName(link: PageLink): string {
  if (link.name) return link.name;
  const slug = link.path.replace(/\.md$/, "").split("/").pop() ?? link.path;
  return slug
    .split("-")
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

/** What Atlas is asked for an intro: a note to the introducer only, never to the person. */
export function introAsk(reach: ReachEntry): string {
  const name = linkName(reach.page);
  const via = reach.via[0];
  const through = via ? linkName(via) : "whoever knows them";
  const pages = [reach.page.path, ...(via ? [via.path] : [])].join(" and ");
  return `Ask ${through} to introduce me to ${name}. Draft the note to ${through} only, with a forwardable paragraph; nothing to ${name} directly. Their People pages: ${pages}.`;
}
