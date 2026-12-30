// The Work page, opened by the rail's Work row: what Work is, a tile per business area with one
// live figure, what needs the user there by the area page's own count and what can be started, the
// tile the way in; and one ask box, which the tiles' starts and its own words work together with.
// Its states are the area page's: a failed read of what needs the user, first run, out of reach.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { dealsSaid } from "../../src/renderer/app/work/area-figure";
import { sizesIn } from "../../src/renderer/app/work/WorkOverview";
import { atlasWork } from "./fake-atlas-work";
import type { FakeEngine } from "./fake-engine";
import { openAreas, railTo, signIn, reachBox, reachAtlas } from "./open-main-window";
import { goOffline } from "./routines-world";
import { engineWith, open, unfoldBox } from "./work-fixtures";

afterEach(() => {
  signIn.verdict = "signed-in";
  vi.useRealTimers();
});

const AREAS = ["Sales", "Marketing", "Finance", "Operations"];
const main = () => screen.getByRole("main");
const BOX = "Ask Atlas about your work";
const box = () => {
  unfoldBox();
  return screen.getByRole("textbox", { name: BOX });
};
const card = (area: string) => within(main()).getByRole("article", { name: area });
const needsIn = (area: string) =>
  within(card(area)).queryByRole("region", { name: /blocked|approve/ });
const door = (area: string) => within(card(area)).getByRole("button", { name: `Open ${area}` });

/** Atlas's own work stopped on HubSpot, which the engine places in Sales. */
function stuckInSales(engine: FakeEngine, ids: readonly string[]) {
  engine.providers = [...engine.providers, "hubspot" as never];
  for (const id of ids)
    atlasWork(
      engine,
      `hubspot-${id}`,
      {
        title: `HubSpot stopped ${id}`,
        needs_you: true,
        stuck: {
          fix: "connect",
          reason: "HubSpot no longer accepts Atlas's sign-in.",
          connector: "hubspot",
        },
        area: "sales",
      },
      { status: "waiting", wait_reason: "connect" },
    );
}

it("with nothing waiting, says what Work is, offers one box and a card per area that opens it", async () => {
  const { user } = await open(engineWith(), "Work");
  expect(
    within(main()).getByText("Sales, marketing, finance, and operations in one place."),
  ).toBeVisible();
  expect(await reachBox(BOX)).toHaveAttribute(
    "placeholder",
    "Ask about a deal, a campaign, cash or what's still open",
  );
  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(
      within(main())
        .getAllByRole("article")
        .map((one) => one.getAttribute("aria-label")),
    ).toEqual(AREAS),
  );
  expect(card("Sales")).toHaveTextContent("Deals, outreach, and buyer follow-ups.");
  // An area is its name and what is true in it: no picture stands over them.
  for (const area of AREAS) expect(card(area).querySelector("canvas, img")).toBeNull();
  expect(card("Sales").querySelector("h2")).toHaveClass("font-medium");
  // The tile is its door, and its first starts stand on it.
  expect(within(card("Sales")).getByRole("button", { name: "People to sell to" })).toBeVisible();
  // Nothing waits: no needs, no count, and never a sentence saying there is nothing.
  for (const area of AREAS) expect(needsIn(area)).toBeNull();
  expect(card("Sales").querySelector("[data-rail-badge], [data-work-count]")).toBeNull();
  expect(main().textContent).not.toMatch(/nothing/i);
  expect(main().querySelector(".dotlight")).toBeNull();
  for (const area of AREAS) {
    await user.click(within(card(area)).getByRole("button", { name: `Open ${area}` }));
    expect(await screen.findByRole("heading", { level: 1, name: area })).toBeVisible();
    await railTo(user, "Work");
    await screen.findByRole("heading", { level: 1, name: "Work" });
  }
});

it("with things waiting, lists them on their own area's tile, counted as the area page and the rail count them", async () => {
  const engine = engineWith();
  stuckInSales(engine, ["a", "b"]);
  const { user } = await open(engine, "Work");
  const needs = await waitFor(() => {
    const found = needsIn("Sales");
    if (!found) throw new Error("no Needs you yet");
    return found;
  });
  const rows = within(needs).getAllByRole("button", { name: /^HubSpot stopped/ });
  expect(rows).toHaveLength(2);
  expect(needsIn("Finance")).toBeNull();
  expect(main().querySelector("[data-page-line]")).toHaveTextContent("2 blocked");
  expect(within(card("Sales")).getByRole("button", { name: "2 blocked" })).toBeVisible();
  expect(card("Sales").querySelector("[data-work-count]")).toHaveAttribute("data-work-count", "2");
  expect(card("Finance").querySelector("[data-work-count]")).toBeNull();
  // The rail's Work menu counts the area by the same rule.
  const workMenu = await openAreas(user);
  expect(within(workMenu).getByRole("menuitem", { name: "Sales, 2 need you" })).toBeVisible();
  await user.keyboard("{Escape}");
  expect(main().querySelector(".dotlight")).toBeNull();
  // A row opens its thing on Needs you.
  await user.click(rows[0] as HTMLElement);
  expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
  // On the area's page, the same two.
  await railTo(user, "Work");
  await user.click(
    await within(await screen.findByRole("article", { name: "Sales" })).findByRole("button", {
      name: "Open Sales",
    }),
  );
  await screen.findByRole("heading", { level: 1, name: "Sales" });
  const there = await within(main()).findByRole("region", { name: / blocked$/ });
  expect(within(there).getAllByRole("button", { name: /^HubSpot stopped/ })).toHaveLength(2);
});

it("gives a card one live figure: Sales its open deals, Operations its open items", async () => {
  const engine = engineWith();
  engine.handlers["open_item.list"] = (_params, { answer }) =>
    answer({ items: [], total: 7, next_offset: null } as never);
  stuckInSales(engine, ["a"]);
  await open(engine, "Work");
  await waitFor(() =>
    expect(card("Operations").querySelector("[data-work-figure]")).toHaveTextContent("7open items"),
  );
  // With nothing true to count, a tile says what the area is for.
  expect(card("Sales").querySelector("[data-work-figure]")).toBeNull();
  expect(card("Sales")).toHaveTextContent("Deals, outreach, and buyer follow-ups.");
});

it("adds deals up in each currency, the largest first, never across them", () => {
  const deal = (amount: number, currency: string) => ({ deal: { amount, currency } }) as never;
  expect(dealsSaid([deal(40_000, "USD"), deal(8_000, "EUR"), deal(22_500, "USD")])).toEqual({
    value: "$62,500",
    word: "and €8,000 in 3 open deals",
  });
  expect(dealsSaid([deal(9_000, "USD")])?.word).toBe("in 1 open deal");
  expect(dealsSaid([])).toBeNull();
});

it("says only that the read failed when what needs the user can't be read", async () => {
  const engine = engineWith();
  engine.handlers["execution.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  await open(engine, "Work");
  expect(
    await within(main()).findByText("Atlas couldn't read its work. Nothing was changed."),
  ).toBeVisible();
  expect(within(main()).queryByRole("textbox")).toBeNull();
  expect(within(main()).queryByRole("article")).toBeNull();
});

it("keeps Work and its ask box beside the email offer on first run", async () => {
  const engine = engineWith({ mail: false });
  engine.discovery = { ...engine.discovery, state: "waiting" };
  await open(engine, "Work");
  expect(
    await within(main()).findByText("Connect your email and Atlas starts looking."),
  ).toBeVisible();
  expect(await reachBox(BOX)).toBeVisible();
  expect(within(main()).getAllByRole("article").length).toBeGreaterThan(0);
});

it("out of reach, the box and the starts wait and the cards stay readable", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = engineWith();
  await open(engine, "Work");
  await waitFor(() => expect(within(main()).getAllByRole("article").length).toBeGreaterThan(0));
  reachAtlas();
  await waitFor(() => expect(box()).toBeEnabled());
  await goOffline(engine);
  await waitFor(() => expect(box()).toBeDisabled());
  expect(box()).toHaveAttribute("placeholder", "Atlas can't start anything until it's back.");
  const start = within(main()).getByRole("button", { name: "Make a 6-slide deck" });
  expect(start).toHaveAttribute("aria-disabled", "true");
  expect(within(card("Operations")).getByRole("button", { name: "Open Operations" })).toBeEnabled();
});

it("uses the same uniform ask bar as Home with a plain + attach button and send key on input", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Work");
  const form = (await reachBox(BOX)).closest("form") as HTMLFormElement;
  const attach = await within(form).findByRole("button", { name: "Attach a file" });
  expect(attach).toBeVisible();
  expect(within(form).queryByRole("button", { name: "Start" })).toBeNull();

  await user.type(box(), "Which deals slipped?");
  expect(within(form).getByRole("button", { name: "Start" })).toBeVisible();
});

describe("the box and the tiles are one thing", () => {
  const start = (area: string, title: string) =>
    within(card(area)).getByRole("button", { name: title });
  const created = (engine: FakeEngine) =>
    engine.requests.flatMap(({ method, params }) =>
      method === "session.create" ? [params as { area?: string; starter?: string }] : [],
    );
  const said = (engine: FakeEngine) =>
    engine.requests.flatMap(({ method, params }) =>
      method === "prompt.submit" ? [(params as { text: string }).text] : [],
    );

  it("says a start's words while the hand is on it: beside the sun, and in the box once it is open", async () => {
    const { user } = await open(engineWith(), "Work");
    await waitFor(() => expect(start("Sales", "People to sell to")).toBeVisible());
    await user.hover(start("Sales", "People to sell to"));
    expect(screen.getByRole("button", { name: "Find me …" })).toBeVisible();
    await user.unhover(start("Sales", "People to sell to"));
    expect(screen.queryByRole("button", { name: "Find me …" })).toBeNull();
    await reachBox(BOX);
    await user.hover(start("Sales", "People to sell to"));
    expect(box()).toHaveAttribute("placeholder", "Find me …");
    await user.unhover(start("Sales", "People to sell to"));
    expect(box()).toHaveAttribute(
      "placeholder",
      "Ask about a deal, a campaign, cash or what's still open",
    );
  });

  it("holds a start that wants the rest of its words, and sends both as that area's", async () => {
    const engine = engineWith();
    const { user } = await open(engine, "Work");
    await waitFor(() => expect(start("Sales", "People to sell to")).toBeVisible());
    await user.click(start("Sales", "People to sell to"));
    await waitFor(() => expect(box()).toHaveFocus());
    const held = () => screen.queryByRole("button", { name: "Not “People to sell to”" });
    expect(held()).toBeVisible();
    await user.keyboard("{Escape}");
    expect(held()).toBeNull();
    await user.click(start("Sales", "People to sell to"));
    await user.type(box(), "CFOs in Austin{Enter}");
    await waitFor(() => expect(said(engine)).toEqual(["Find me CFOs in Austin"]));
    expect(created(engine)[0]).toMatchObject({ area: "sales", starter: "prospecting" });
  });

  it("lights the starts its words name, best first, and opens the area they are about", async () => {
    const { user } = await open(engineWith(), "Work");
    await user.type(await reachBox(BOX), "can we afford it");
    expect(card("Finance")).toHaveAttribute("data-called");
    expect(card("Sales")).not.toHaveAttribute("data-called");
    const [first] = card("Finance").querySelectorAll("[data-work-start]");
    expect(first).toHaveAccessibleName("Can you afford it");
    await user.keyboard("{ArrowUp}");
    expect(first).toHaveFocus();
  });

  it("marks a start that waits on an app with that app's own logo, never the plug", async () => {
    const engine = engineWith();
    engine.providers = [...engine.providers, "hubspot" as never];
    const { user } = await open(engine, "Work");
    await user.type(await reachBox(BOX), "quiet big deals chased");
    const waiting = await within(card("Sales")).findByRole("button", {
      name: "Quiet big deals chased",
    });
    expect(waiting).toHaveAccessibleDescription(/HubSpot/);
    expect(waiting.querySelector('[data-app-logo="hubspot"]')).not.toBeNull();
    expect(waiting.querySelector('[data-icon="plug"]')).toBeNull();
  });

  it("walks its tiles with the arrows: down inside one, across to the next", async () => {
    const { user } = await open(engineWith(), "Work");
    await waitFor(() => expect(start("Sales", "People to sell to")).toBeVisible());
    act(() => door("Sales").focus());
    await user.keyboard("{ArrowRight}");
    expect(door("Marketing")).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(card("Marketing").contains(document.activeElement)).toBe(true);
    expect(door("Marketing")).not.toHaveFocus();
    await user.keyboard("{ArrowLeft}");
    expect(card("Sales").contains(document.activeElement)).toBe(true);
  });
});

describe("how much a tile holds", () => {
  it("grows its rows with the window to seven, and a short window's are two or three", () => {
    expect([1_200, 900, 640, 560, 420, 300].map((tall) => sizesIn(tall).rows)).toEqual([
      7, 7, 5, 5, 5, 3,
    ]);
  });

  it("stands Make as its pieces where there is height for them, and never taller than 560", () => {
    expect(sizesIn(420).art).toBeNull();
    const tall = sizesIn(1_200);
    expect(tall.art).toBe(272);
    expect(150 + tall.rows * 36).toBeLessThanOrEqual(560);
  });
});
