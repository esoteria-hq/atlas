// Who is on a meeting (old Atlas apps/desktop/src/renderer/views/atlas/CalendarData.ts `whoOf`):
// each attendee joined to their Rolodex record by name or address, the user known by their own
// addresses; and, for a meeting with many, its guests as one line (issue 54): the user left out,
// the people the Rolodex has first, a few named and the rest counted.
import { nameOfAddress } from "../../../shared/address-name";
import type { Person } from "../../api/people";
import { nameOf } from "../rolodex";

/** The user, as a meeting's guest list knows them: by name, or by any address that is theirs. */
export interface Me {
  name: string | null;
  addresses: readonly string[];
}

/** Someone on a meeting, joined to their Rolodex record when it has them. */
export interface Who {
  /** As the Rolodex names them, else as the calendar lists them (often an address). */
  name: string;
  you: boolean;
  person: Person | null;
  /** Their address, when the calendar lists them by one. */
  address: string | null;
}

/** Up to this many guests show one by one; past it they are one line with See all. */
export const ONE_BY_ONE = 6;

const isAddress = (listed: string) => /^[^\s@]+@[^\s@]+$/.test(listed.trim());

/** Each attendee, joined to the Rolodex by name or any of its addresses (a calendar often lists
 * only the address), and named as the Rolodex names them; the user marked by name or address. */
export function whoOf(attendees: readonly string[], people: readonly Person[], me: Me): Who[] {
  const mine = new Set(me.addresses.map((a) => a.toLowerCase()));
  return attendees.map((attendee) => {
    const listed = attendee.trim();
    const address = isAddress(listed) ? listed.toLowerCase() : null;
    const person =
      people.find(
        (p) =>
          p.name === listed ||
          nameOfAddress(p.email) === listed ||
          (!!address &&
            [p.email, ...(p.also ?? [])].some((known) => known.toLowerCase() === address)),
      ) ?? null;
    const name = person?.name && address ? person.name : listed;
    const you = (!!address && mine.has(address)) || (!!me.name && name === me.name);
    return { name, you, person, address };
  });
}

/** How a guest reads: their name and, under it, what their record says they are; someone Atlas
 * knows only by address as the part before the @, the domain under it, never the raw address. */
export function shownAs(w: Who): { name: string; about: string } {
  if (w.person) {
    const about = [w.person.company, w.person.title].filter(Boolean).join(", ");
    return { name: nameOf(w.person), about };
  }
  if (w.address) {
    const at = w.address.lastIndexOf("@");
    return { name: w.address.slice(0, at), about: w.address.slice(at + 1) };
  }
  return { name: w.name, about: "" };
}

/** Everyone invited but the user. */
export interface Guests {
  /** In the Rolodex, in the calendar's order. */
  known: Who[];
  /** The rest, in the calendar's order. */
  others: Who[];
}

/** A meeting's guests: the user left out, those the Rolodex has before the rest. */
export function guestsOf(who: readonly Who[]): Guests {
  const guests = who.filter((w) => !w.you);
  return {
    known: guests.filter((w) => w.person !== null),
    others: guests.filter((w) => w.person === null),
  };
}

/** How many guests there are. */
export const countOf = (guests: Guests) => guests.known.length + guests.others.length;

/** The line's words: up to three people Atlas knows by name (topped up to two from the rest when
 * it knows fewer), how many others, and everyone counted. */
export function lineOf(guests: Guests): { named: string[]; others: number; count: number } {
  const count = countOf(guests);
  const known = guests.known.slice(0, 3);
  const named = [...known, ...guests.others.slice(0, Math.max(0, 2 - known.length))].map(
    (w) => shownAs(w).name,
  );
  return { named, others: count - named.length, count };
}

/** Who organizes a meeting by the calendar's address for them: "you", their name, or null when
 * the calendar names no one. */
export function organizerOf(
  address: string | null | undefined,
  people: readonly Person[],
  me: Me,
): string | null {
  const [w] = address?.trim() ? whoOf([address], people, me) : [];
  if (!w) return null;
  return w.you ? "you" : shownAs(w).name;
}
