// The Rolodex's own sentences (old Atlas apps/desktop/src/renderer/lib/rolodex.ts and
// views/atlas/RolodexModel.ts; .scratch/rolodex-wiki/spec.md, The app): how far the first fill
// has read, what someone is to the user in a word, when they were last in touch, and the intro
// Atlas is asked for. People are named by their page's path.
import type {
  PageLink,
  ReachEntry,
  RolodexFillStopped,
  RolodexFirstFill,
  RolodexPageEntry,
} from "../../api/rolodex-pages";
import { toast } from "../../components/toast";
import { andList, dayLabel, dayWord, fmtAmount } from "./people-words";
import { tabOf } from "./rolodex-tabs";

export const OFF = "Atlas hasn't answered yet. Changes to your records wait until it's back.";

/** While Atlas can't be reached a change waits, and a toast says so: true then. */
export function waitsForAtlas(offline: boolean): boolean {
  if (offline) toast(OFF);
  return offline;
}

/** How far the first fill has got, while a source not stopped goes on: the people left to read
 * once the mail is read back, else how far back it has read; null before it begins and once
 * nothing goes on. */
export function firstFillLine(
  fill: RolodexFirstFill,
  now: number,
  zone: string | undefined,
): string | null {
  if (!fill.begun || !fill.going_on) return null;
  const left = fill.people_left;
  if (left)
    return `Atlas is still filling your Rolodex: ${left} ${left === 1 ? "person" : "people"} left to read.`;
  const back = dayWord(fill.reached_back_to, now, zone);
  return back
    ? `Atlas is still filling your Rolodex: it has read back to ${back} so far.`
    : "Atlas is still filling your Rolodex from your mail, calendar and documents.";
}

/** The first fill stopped partway by a lost sign-in, and what brings in the rest; the account
 * too when the user has more than one of that app. */
export function stoppedLine(stop: RolodexFillStopped): string {
  const lost = stop.account ? `${stop.app} (${stop.account})` : stop.app;
  return `Atlas stopped filling your Rolodex when it lost access to ${lost}. Reconnect ${stop.app} to bring in the rest.`;
}

/** What someone is to the user, in a word, as their page says. */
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

/** A page's relationship in a word: its tab's for a person, else what its top block says; what a
 * deal's or a topic's page is. */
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

/** "Last in touch Sep 3"; "Never in touch" for someone with no touch on their page. The page's
 * own dated touches (`touched`, the newest day a Touches line names, as code writes them) say it
 * when the top block has no last touch, so the head never contradicts the page (R126, D4). */
export function touchWords(
  entry: RolodexPageEntry,
  now: number,
  zone: string | undefined,
  touched: string | null = null,
): string {
  const { lead, day } = touchParts(entry, now, zone, touched);
  return day ? `${lead} ${day}` : lead;
}

/** `touchWords` in its two parts: Atlas's words and the day, which is the user's data (R133). */
export function touchParts(
  entry: RolodexPageEntry,
  now: number,
  zone: string | undefined,
  touched: string | null = null,
): { lead: string; day: string | null } {
  const day = dayLabel(entry.last_touch ?? touched, now, zone);
  return day ? { lead: "Last in touch", day } : { lead: "Never in touch", day: null };
}

/** The newest day the page's touch lines name ("- 2026-11-08 · email · …"), YYYY-MM-DD; null when
 * it lists none. */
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

/** A day from a top block as the page says it, on the calendar of `zone`: "Today", "Sep 3",
 * "Sep 3 2025". */
export const dayOf = (day: string | null | undefined, now: number, zone: string | undefined) =>
  dayLabel(day, now, zone);

/** A deal's stage as a word: "Negotiating". */
export const stageWord = (stage: string) => stage.charAt(0).toUpperCase() + stage.slice(1);

/** Who is in a topic in a row's room: up to three by name, else two and how many more. */
function whoIsIn(names: readonly string[]): string | null {
  if (names.length === 0) return null;
  if (names.length <= 3) return andList(names);
  return `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
}

/** The line under a page's name in the list:a person's company; a deal's company, stage and
 * amount; who is in a topic. */
export function rowLine(entry: RolodexPageEntry): string | null {
  if (entry.kind === "topic") return whoIsIn(entry.people.map(linkName));
  if (entry.kind !== "deal" || !entry.deal) return entry.company_name;
  const { stage, amount, currency } = entry.deal;
  return [
    entry.company_name,
    stageWord(stage),
    amount !== null ? fmtAmount(amount, currency) : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** A link's words: the page's name, else its path's last part as words. */
export function linkName(link: PageLink): string {
  if (link.name) return link.name;
  const slug = link.path.replace(/\.md$/, "").split("/").pop() ?? link.path;
  return slug
    .split("-")
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

/** What Atlas is asked for an intro: a note to the one who knows them only, never to the person. */
export function introAsk(reach: ReachEntry): string {
  const name = linkName(reach.page);
  const via = reach.via[0];
  const through = via ? linkName(via) : "whoever knows them";
  const pages = [reach.page.path, ...(via ? [via.path] : [])].join(" and ");
  return `Ask ${through} to introduce me to ${name}. Draft the note to ${through} only, with a forwardable paragraph; nothing to ${name} directly. Their Rolodex pages: ${pages}.`;
}
