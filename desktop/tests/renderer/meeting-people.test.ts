// Who is on a meeting.
import { expect, it } from "vitest";
import type { Person } from "../../src/renderer/api/people";
import {
  guestsOf,
  lineOf,
  organizerOf,
  relationshipOf,
  shownAs,
  whoOf,
} from "../../src/renderer/app/calendar/meeting-people";
import { firstNameOf } from "../../src/renderer/app/rolodex/people-words";

const priya: Person = {
  id: "priya",
  email: "Priya@Acme.com",
  name: "Priya Shah",
  company: "Acme",
  title: "Head of Procurement",
  relationship: "prospect",
};
const marcus: Person = {
  id: "marcus",
  email: "marcus@globex.com",
  also: ["m.lee@globex.io"],
  name: "Marcus Lee",
  relationship: "client",
};
const DANA = { name: "Dana Kim", addresses: ["dana@keel.com", "dana.kim.example@gmail.com"] };
const NOBODY = { name: null, addresses: [] };

it("a guest listed by address is named as the Rolodex names them", () => {
  const [who] = whoOf(["priya@acme.com"], [priya], DANA);
  expect(who).toEqual({ name: "Priya Shah", you: false, person: priya, address: "priya@acme.com" });
});

it("a guest the Rolodex has under another of their addresses is them", () => {
  const [who] = whoOf(["M.Lee@globex.io"], [marcus], NOBODY);
  expect(who?.person).toBe(marcus);
});

it("a guest the Rolodex doesn't have shows the part before the @, the domain under it", () => {
  const shown = (address: string) => whoOf([address], [priya], NOBODY).map(shownAs)[0];
  expect(whoOf(["guestexample10@gmail.com"], [priya], NOBODY)[0]?.name).toBe(
    "guestexample10@gmail.com",
  );
  expect(shown("guestexample10@gmail.com")).toEqual({
    name: "guestexample10",
    about: "gmail.com",
  });
  expect(shown("priya@acme.com")).toEqual({
    name: "Priya Shah",
    about: "Acme, Head of Procurement",
  });
  expect(firstNameOf("Priya Shah")).toBe("Priya");
});

it("the user is known by any of their own addresses, or by their name", () => {
  const who = whoOf(
    ["Dana.Kim.Example@gmail.com", "dana@keel.com", "Dana Kim", "ana@keel.com"],
    [],
    DANA,
  );
  expect(who.map((w) => w.you)).toEqual([true, true, true, false]);
});

it("the guests leave the user out and put those the Rolodex has first, in the calendar's order", () => {
  const who = whoOf(
    ["a@x.org", "dana@keel.com", "marcus@globex.com", "b@x.org", "priya@acme.com"],
    [priya, marcus],
    DANA,
  );
  const guests = guestsOf(who);
  expect(guests.known.map((w) => w.name)).toEqual(["Marcus Lee", "Priya Shah"]);
  expect(guests.others.map((w) => w.address)).toEqual(["a@x.org", "b@x.org"]);
});

it("the line names up to three people Atlas knows, at least two, and counts the rest", () => {
  const others = Array.from({ length: 9 }, (_, i) => `guest${i}@x.org`);
  const known = (people: Person[]) =>
    lineOf(guestsOf(whoOf([...people.map((p) => p.email), ...others], people, DANA)));
  const ana = { ...priya, id: "ana", email: "ana@acme.com", name: "Ana Ruiz" };
  const raj = { ...priya, id: "raj", email: "raj@acme.com", name: "Raj Iyer" };

  expect(known([priya, marcus, ana, raj])).toEqual({
    named: ["Priya Shah", "Marcus Lee", "Ana Ruiz"],
    others: 10,
    count: 13,
  });
  expect(known([priya, marcus])).toEqual({
    named: ["Priya Shah", "Marcus Lee"],
    others: 9,
    count: 11,
  });
  expect(known([])).toEqual({ named: ["guest0", "guest1"], others: 7, count: 9 });
});

it("names who organizes it: the user as you, a guest as the Rolodex names them", () => {
  expect(organizerOf("priya@acme.com", [priya], DANA)).toBe("Priya Shah");
  expect(organizerOf("dana@keel.com", [priya], DANA)).toBe("you");
  expect(organizerOf("ops@x.org", [priya], DANA)).toBe("ops");
  expect(organizerOf("", [priya], DANA)).toBeNull();
  expect(organizerOf(undefined, [priya], DANA)).toBeNull();
});

it("labels a person's relationship or band subtly, skipping unplaced bands", () => {
  expect(relationshipOf(priya)).toBe("Prospect");
  expect(relationshipOf(marcus)).toBe("Client");
  expect(relationshipOf({ relationship: null, profile: { band: "investors" } })).toBe("Investor");
  expect(relationshipOf({ relationship: null, profile: { flags: { colleague: true } } })).toBe(
    "Colleague",
  );
  expect(relationshipOf({ relationship: "not_needed" })).toBeNull();
  expect(relationshipOf({ relationship: null, profile: { band: "met" } })).toBeNull();
});
