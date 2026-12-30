// What else the app already reads that is about someone: the meetings they are on, and what waits
// in Needs you that reaches them. By their name and addresses, or a company's own domains.
import type { ApprovalCard, RolodexPageEntry } from "../../../contract/generated";
import { type CalendarMeeting, useMeetings } from "../../api/meetings";
import { type Need, needWords } from "../../api/needs";
import { useRepZone } from "../../api/settings";
import type { IconName } from "../../components/icon";
import { dayOf, type Zone } from "../../lib/day-clock";
import { endOf, monthWindow, startOf } from "./calendar-words";

interface Them {
  names: ReadonlySet<string>;
  addresses: ReadonlySet<string>;
  domains: ReadonlySet<string>;
}

const folded = (words: readonly string[]) =>
  new Set(words.map((word) => word.trim().toLowerCase()).filter(Boolean));

/** An address on its own or in "Priya Shah <priya@acme.com>". */
const ADDRESS = /[^\s<>@,;]+@[^\s<>@,;]+/g;

export const themOf = ({
  names,
  handles,
  domains = [],
}: {
  names: readonly string[];
  handles: readonly string[];
  domains?: readonly string[];
}): Them => ({
  names: folded(names),
  addresses: folded(handles.flatMap((handle) => handle.match(ADDRESS) ?? [handle])),
  domains: folded(domains),
});

export const entryThem = (entry: Pick<RolodexPageEntry, "name" | "emails">): Them =>
  themOf({ names: [entry.name], handles: entry.emails });

/** Whether `said` (a guest or a recipient, as a calendar or a draft names one) is one of them. */
export function isThem(said: string, them: Them): boolean {
  const whole = said.trim().toLowerCase();
  if (them.names.has(whole) || them.addresses.has(whole)) return true;
  return (whole.match(ADDRESS) ?? []).some(
    (address) =>
      them.addresses.has(address) || them.domains.has(address.slice(address.lastIndexOf("@") + 1)),
  );
}

export const meetingsWith = (meetings: readonly CalendarMeeting[], them: Them): CalendarMeeting[] =>
  meetings.filter((m) => !m.flags?.declined && m.attendees.some((said) => isThem(said, them)));

/** The soonest of these that isn't over. */
export const nextOf = (meetings: readonly CalendarMeeting[], now: number, zone?: Zone) =>
  meetings
    .filter((m) => endOf(m, zone) > now)
    .sort((a, b) => startOf(a, zone) - startOf(b, zone))
    .at(0) ?? null;

function reached({ body }: ApprovalCard): readonly string[] {
  if (body.kind === "email.send") return [...body.email.to, ...body.email.cc, ...body.email.bcc];
  if (body.kind === "calendar.change") return body.calendar.attendees;
  if (body.kind === "imessage.send") return [body.text_message.to, ...body.text_message.people];
  return [];
}

export type CardNeed = Extract<Need, { from: "approval" }>;

/** What waits on the user that would reach them, in Needs you's own order: of cards it groups, the
 * ones that do, each by itself. */
export const needsAbout = (needs: readonly Need[], them: Them): CardNeed[] =>
  needs.flatMap((need): CardNeed[] => {
    if (need.from !== "approval" || need.leaving) return [];
    const { group, ...alone } = need;
    return (group ?? [need.part])
      .filter((part) => reached(part.card).some((said) => isThem(said, them)))
      .map((part) => ({ ...alone, part, key: `card:${part.card.id}` }));
  });

const CALENDAR_SORT = { create: "Invite", update: "Changed meeting", cancel: "Cancellation" };

/** A waiting card where the page already says who it is to: what sort it is, and what about. */
export function draftWords(need: CardNeed): { icon: IconName; title: string; sort: string } {
  const { body } = need.part.card;
  const { title } = needWords(need);
  if (body.kind === "email.send")
    return { icon: "mail", title: body.email.subject || title, sort: "Email" };
  if (body.kind === "calendar.change") {
    const { action, title: name } = body.calendar;
    const sort = action === "respond" ? "Answer" : CALENDAR_SORT[action];
    return { icon: "cal", title: name || title, sort };
  }
  return { icon: "chat", title, sort: "Text" };
}

/** Last month's, this month's and next month's meetings, the windows the Calendar reads. */
export function useMeetingsAround(now: number, enabled = true): CalendarMeeting[] {
  const zone = useRepZone();
  const at = dayOf(now, zone);
  const [y, mo] = [at.getFullYear(), at.getMonth()];
  const [lastFrom, lastTo] = monthWindow(y, mo - 1, zone);
  const [thisFrom, thisTo] = monthWindow(y, mo, zone);
  const [nextFrom, nextTo] = monthWindow(y, mo + 1, zone);
  const reads = [
    useMeetings(lastFrom, lastTo, enabled),
    useMeetings(thisFrom, thisTo, enabled),
    useMeetings(nextFrom, nextTo, enabled),
  ];
  const seen = new Set<string>();
  return reads
    .flatMap((read) => read.data?.meetings ?? [])
    .filter((m) => !seen.has(m.id) && !!seen.add(m.id));
}
