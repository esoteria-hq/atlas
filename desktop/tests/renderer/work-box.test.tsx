// The area box: each area's grey words word for word; `Anything` sends the words alone; a chosen
// starter sends its words then the user's; Escape returns the key to `Anything`; out of reach the
// box waits with its line; the keycaps step aside while a card is lit; a starter that acts in
// another app fills the box and starts nothing until Return, which sends its sentence once.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AREAS } from "../../src/renderer/app/work/areas";
import type { FakeEngine } from "./fake-engine";
import { connectionView } from "./fake-connections";
import { railTo, signIn } from "./open-main-window";
import { goOffline } from "./routines-world";
import { engineWith, open, quiet } from "./work-fixtures";

afterEach(() => {
  signIn.verdict = "signed-in";
  vi.useRealTimers();
});

const main = () => screen.getByRole("main");
const box = () => {
  const found = main().querySelector<HTMLTextAreaElement>("[data-area-box]");
  if (!found) throw new Error("no area box");
  return found;
};
const startKey = () => within(main()).getByRole("button", { name: /^What to start: / });
const said = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "prompt.submit" ? [(request.params as { text: string }).text] : [],
  );
/** Where each chat the window opened said it was started from, without its request key. */
const created = (engine: FakeEngine) =>
  engine.requests.flatMap(({ method, params }) => {
    if (method !== "session.create") return [];
    const { request_key: _key, ...from } = params as Record<string, unknown>;
    return [from];
  });

it("prints each area's grey words, word for word", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Sales");
  const words: [string, string][] = [
    ["Sales", "Ask about a deal, a buyer or who to reach"],
    ["Marketing", "Ask for a plan, an ad or what competitors changed"],
    ["Finance", "Ask about cash, spend or an invoice"],
    ["Operations", "Ask for a time, a vendor check or what's still open"],
  ];
  for (const [label, placeholder] of words) {
    await railTo(user, label);
    await screen.findByRole("heading", { level: 1, name: label });
    await waitFor(() => expect(box()).toHaveAttribute("placeholder", placeholder));
    expect(startKey()).toHaveTextContent("Anything");
  }
});

it("sends the words alone with Anything, and opens the new chat", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Sales");
  await user.click(box());
  await user.type(box(), "Who should I call today?{Enter}");
  await waitFor(() => expect(said(engine)).toEqual(["Who should I call today?"]));
  await waitFor(() =>
    expect(screen.queryByRole("heading", { level: 1, name: "Sales" })).toBeNull(),
  );
});

it("sends a chosen starter's words then the user's, and Escape returns the key to Anything", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Sales");
  await user.click(await within(main()).findByRole("button", { name: "People to sell to" }));
  await waitFor(() => expect(document.activeElement).toBe(box()));
  expect(startKey()).toHaveTextContent("People to sell to");
  expect(box()).toHaveAttribute("placeholder", "Find me …");
  expect(engine.calls).not.toContain("session.create");
  await user.keyboard("{Escape}");
  expect(startKey()).toHaveTextContent("Anything");
  await user.click(await within(main()).findByRole("button", { name: "People to sell to" }));
  await user.type(box(), "CFOs at mid-size manufacturers{Enter}");
  await waitFor(() => expect(said(engine)).toEqual(["Find me CFOs at mid-size manufacturers"]));
});

it("tells Atlas a chat started here is the area's, with the starter that began it", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Sales");
  await user.click(box());
  await user.type(box(), "Who should I call today?{Enter}");
  await waitFor(() => expect(said(engine)).toHaveLength(1));
  await railTo(user, "Sales");
  await user.click(await within(main()).findByRole("button", { name: "People to sell to" }));
  await user.type(box(), "CFOs at mid-size manufacturers{Enter}");
  await waitFor(() => expect(said(engine)).toHaveLength(2));
  expect(created(engine)).toEqual([
    { area: "sales", chat_mode: "direct" },
    { area: "sales", starter: "prospecting", chat_mode: "direct" },
  ]);
});

it("chooses an unfinished starter from the start key's menu", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Finance");
  await waitFor(() => expect(startKey()).toBeEnabled());
  await user.click(startKey());
  const menu = await screen.findByRole("menu");
  const items = within(menu)
    .getAllByRole("menuitemradio")
    .map((item) => item.textContent);
  expect(items[0]).toBe("Anything");
  expect(items).toContain("Why a number moved");
  expect(items).not.toContain("Payments matched to invoices");
  await user.click(within(menu).getByRole("menuitemradio", { name: "Why a number moved" }));
  expect(startKey()).toHaveTextContent("Why a number moved");
});

it("puts a starter that acts in another app in the box, and only Return starts it, once", async () => {
  const engine = engineWith();
  engine.providers = [...engine.providers, "hubspot" as never];
  engine.connections.push(connectionView("hubspot-1", { provider: "hubspot", address: "acme" }));
  const { user } = await open(engine, "Sales");
  await user.click(await within(main()).findByRole("button", { name: /^All \d+$/ }));
  await user.click(await within(main()).findByRole("button", { name: "Quiet big deals chased" }));
  await waitFor(() => expect(document.activeElement).toBe(box()));
  const sentence =
    "In HubSpot, find every deal over $50k with no activity in 30 days and add a follow-up task for each deal's owner.";
  expect(box()).toHaveValue(sentence);
  expect(startKey()).toHaveTextContent("Quiet big deals chased");
  expect(engine.calls).not.toContain("session.create");
  expect(said(engine)).toEqual([]);
  await user.keyboard("{Enter}");
  await waitFor(() => expect(said(engine)).toEqual([sentence]));
  await railTo(user, "Sales");
  await user.click(await within(main()).findByRole("button", { name: /^All \d+$/ }));
  await user.click(await within(main()).findByRole("button", { name: "Quiet big deals chased" }));
  await waitFor(() => expect(box()).toHaveValue(sentence));
  await waitFor(() => expect(document.activeElement).toBe(box()));
  await user.keyboard("{Escape}");
  expect(box()).toHaveValue("");
  expect(startKey()).toHaveTextContent("Anything");
  expect(said(engine)).toEqual([sentence]);
});

it("hides the keycaps while a card is lit: one invitation on the page", async () => {
  const engine = engineWith();
  engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
  const { user } = await open(engine, "Sales");
  const tile = await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  expect(main().querySelectorAll("[data-ask-cue]")).toHaveLength(1);
  await user.click(tile);
  await within(main()).findByRole("button", { name: "Add routine" });
  await waitFor(() => expect(main().querySelectorAll("[data-ask-cue]")).toHaveLength(0));
  expect(main().querySelectorAll("[data-card-say]").length).toBeLessThanOrEqual(1);
});

it("waits with its line while Atlas is out of reach", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = engineWith();
  await open(engine, "Operations");
  await waitFor(() => expect(box()).toBeEnabled());
  await goOffline(engine);
  await waitFor(() => expect(box()).toBeDisabled());
  expect(box()).toHaveAttribute("placeholder", "Atlas can't start anything until it's back.");
  expect(startKey()).toBeDisabled();
  const tile = within(main()).getByRole("button", { name: "A time that works" });
  expect(tile).toHaveAttribute("aria-disabled", "true");
});

it("draws the start key as wide as its own word, 200 px at most, cut with an ellipsis", async () => {
  const { user } = await open(engineWith(), "Operations");
  await waitFor(() => expect(startKey()).toBeEnabled());
  expect(startKey().style.minWidth).toBe("");
  expect(startKey()).toHaveClass("max-w-[200px]");
  await user.click(
    await within(main()).findByRole("button", { name: "A routine in one sentence" }),
  );
  const word = startKey().querySelector("span");
  expect(word).toHaveClass("truncate");
  expect(word).toHaveTextContent("A routine in one sentence");
});

it("marks every row of the start key's menu with its starter's glyph", async () => {
  const { user } = await open(engineWith(), "Sales");
  await user.click(startKey());
  const menu = await screen.findByRole("menu");
  const marks = new Map(
    within(menu)
      .getAllByRole("menuitemradio")
      .map((row) => [row.textContent, row.querySelector("[data-icon]")?.getAttribute("data-icon")]),
  );
  expect(marks.get("Anything")).toBe("spark");
  expect(marks.get("A call written up")).toBe("wave");
  expect(marks.get("People to sell to")).toBe("target");
  expect(marks.get("Who decides on a deal")).toBe("people");
  expect([...marks.values()].every(Boolean)).toBe(true);
});

it("says what its keys do at rest: Hold, the keys, and say it", async () => {
  await open(engineWith(), "Sales");
  const form = box().closest("form");
  if (!form) throw new Error("the area box is in no form");
  const printed = within(form).getByText("and say it");
  expect(printed).toBeVisible();
  expect(printed).toHaveAttribute("aria-hidden", "true");
  expect(within(form).getByText("and speak, or type and press Return")).toBeInTheDocument();
});

const SKILL_IDS = new Set(
  AREAS.flatMap((area) => area.starters.flatMap((one) => [one.id, one.skill])),
);
const HYPHENATED = new RegExp([...SKILL_IDS].filter((id) => id.includes("-")).join("|"));
/** Whether `value` holds a skill id: whole, as a key's part (`starter:<id>`), or, for an id no
 * title could say as a word (`cold-outreach`), anywhere. */
const holdsSkillId = (value: string) =>
  value.split(/[:/]/).some((part) => SKILL_IDS.has(part)) || HYPHENATED.test(value);
/** Every attribute or text in `root` that holds a starter's skill id. */
const skillIdsIn = (root: Element): string[] =>
  [root, ...root.querySelectorAll("*")].flatMap((element) =>
    [
      ...[...element.attributes].map((attribute) => [attribute.name, attribute.value]),
      ...[...element.childNodes].flatMap((node) =>
        node.nodeType === Node.TEXT_NODE ? [["text", node.textContent ?? ""]] : [],
      ),
    ].flatMap(([name, value]) => (holdsSkillId(value ?? "") ? [`${name}=${value}`] : [])),
  );

it("puts no starter's skill id in an area page's DOM, its tiles and start key's menu included", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Sales");
  for (const label of ["Sales", "Marketing", "Finance", "Operations"]) {
    await railTo(user, label);
    await screen.findByRole("heading", { level: 1, name: label });
    await waitFor(() => expect(startKey()).toBeEnabled());
    expect(document.querySelectorAll("[data-starter-tile]").length).toBeGreaterThan(0);
    await user.click(startKey());
    const menu = await screen.findByRole("menu");
    expect(within(menu).getAllByRole("menuitemradio").length).toBeGreaterThan(1);
    expect(skillIdsIn(document.body)).toEqual([]);
    await user.keyboard("{Escape}");
  }
});
