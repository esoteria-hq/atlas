// How things stand with someone, in one wording and two looks, wherever it is said.
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Standing, standingOf, touchWords } from "../../src/renderer/app/rolodex";
import { entryOf } from "./fake-rolodex-pages";

afterEach(cleanup);

const NOW = new Date(2026, 9, 9, 9).getTime();
const who = (fields: Partial<ReturnType<typeof entryOf>>) =>
  entryOf({ path: "people/ola-berg.md", name: "Ola Berg", tab: "clients", ...fields });

it("says the user's own move first, then how lately they were in touch, each one way", () => {
  const says = (fields: Partial<ReturnType<typeof entryOf>>) =>
    standingOf(who(fields), NOW, undefined)?.words;
  expect(says({ user_owes: 2, waiting_on_user: true })).toBe("You owe 2 things");
  expect(says({ user_owes: 1 })).toBe("You owe 1 thing");
  expect(says({ waiting_on_user: true })).toBe("Waiting for your reply");
  expect(says({ last_touch: "2026-10-08" })).toBe("Last in touch yesterday");
  expect(says({ last_touch: "2026-09-15" })).toBe("Quiet since Sep 15");
  expect(says({ last_touch: null })).toBe("No contact yet");
  expect(standingOf(who({ kind: "company" }), NOW, undefined)).toBeNull();
});

it("says a last touch in the same words whatever else waits", () => {
  expect(touchWords(who({ user_owes: 1, last_touch: "2026-10-09" }), NOW, undefined)).toBe(
    "Last in touch today",
  );
});

it("draws a debt and a waiting reply apart: a dark key with a flag, an outline with an envelope", () => {
  const drawn = (fields: Partial<ReturnType<typeof entryOf>>) =>
    render(<Standing entry={who(fields)} now={NOW} zone={undefined} />).container.firstElementChild;
  const debt = drawn({ user_owes: 1 });
  expect(debt).toHaveAttribute("data-light", "amber");
  expect(debt?.querySelector('[data-icon="flag"]')).not.toBeNull();
  const reply = drawn({ waiting_on_user: true });
  expect(reply).toHaveAttribute("data-light", "night");
  expect(reply?.querySelector('[data-icon="mail"]')).not.toBeNull();
});
