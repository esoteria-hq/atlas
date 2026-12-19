// Who is on a meeting: each attendee joined to their Rolodex record by name or address.
import { nameOfAddress } from "../../../shared/address-name";
import type { Band, Person, PersonRelationship } from "../../api/people";
import { nameOf } from "../rolodex";

export interface Me {
  name: string | null;
  addresses: readonly string[];
}

export interface Who {
  name: string;
  you: boolean;
  person: Person | null;
  address: string | null;
}

export const ONE_BY_ONE = 6;

const isAddress = (listed: string) => /^[^\s@]+@[^\s@]+$/.test(listed.trim());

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

export interface Guests {
  known: Who[];
  others: Who[];
}

export function guestsOf(who: readonly Who[]): Guests {
  const guests = who.filter((w) => !w.you);
  return {
    known: guests.filter((w) => w.person !== null),
    others: guests.filter((w) => w.person === null),
  };
}

export const countOf = (guests: Guests) => guests.known.length + guests.others.length;

export function lineOf(guests: Guests): { named: string[]; others: number; count: number } {
  const count = countOf(guests);
  const known = guests.known.slice(0, 3);
  const named = [...known, ...guests.others.slice(0, Math.max(0, 2 - known.length))].map(
    (w) => shownAs(w).name,
  );
  return { named, others: count - named.length, count };
}

export function organizerOf(
  address: string | null | undefined,
  people: readonly Person[],
  me: Me,
): string | null {
  const [w] = address?.trim() ? whoOf([address], people, me) : [];
  if (!w) return null;
  return w.you ? "you" : shownAs(w).name;
}

const RELATIONSHIP_WORD: Partial<Record<Exclude<PersonRelationship, null>, string>> = {
  client: "Client",
  prospect: "Prospect",
  partner: "Partner",
  investor: "Investor",
  advisor: "Advisor",
  vendor: "Vendor",
  personal: "Personal",
};

const BAND_WORD: Partial<Record<Band, string>> = {
  clients: "Client",
  prospects: "Prospect",
  partners: "Partner",
  investors: "Investor",
  advisors: "Advisor",
  vendors: "Vendor",
  team: "Colleague",
  pitches: "Pitch",
  setaside: "Personal",
};

export function relationshipOf(person: Pick<Person, "relationship" | "profile">): string | null {
  if (person.profile?.flags?.colleague) return "Colleague";
  if (person.relationship) return RELATIONSHIP_WORD[person.relationship] ?? null;
  const band = person.profile?.band;
  return band ? (BAND_WORD[band] ?? null) : null;
}
