// An area's page (FIX-SPEC-AREAS 5, A-R1 to A-R4, A-R23): the order of its parts, day one's focus in
// the box, the account that never says there is nothing beside a board that holds something, Needs
// you's two rows, the first run, a failed read of what needs the user, the walk from the box, and a
// press that fills the box bringing it into view (DESIGN-ROUND-START-TILES 7.7, Ruling A).
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { brought } from "../../src/renderer/lib/scroll-into-view";
import { connectionView } from "./fake-connections";
import { atlasWork } from "./fake-atlas-work";
import type { FakeEngine } from "./fake-engine";
import { accountSentences } from "../../src/renderer/app/work/work-words";
import { engineWith, open, quiet } from "./work-fixtures";
import { wireRecord } from "./fake-trail-engine";
import { railTo } from "./open-main-window";
import { must } from "./board-fixtures";

// The board is Builder B's; here it holds a tile, or a `Money` shelf, only when a test says so
// (A-R23, the end review's Finance 1). The area's own money is a test's too.
const board = vi.hoisted(() => ({ holds: false, money: false, figures: false }));
vi.mock("../../src/renderer/app/work/board", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../src/renderer/app/work/board")>()),
  AreaBoard: () =>
    board.holds ? (
      <ul data-board-stub="">
        <li>{board.money ? "Grow $9,600" : "A read"}</li>
      </ul>
    ) : null,
  useBoardReads: () => ({ pages: [], meetings: null, now: 0, files: [] }),
  boardHolds: () => board.holds,
  boardShelves: () => ({
    money: board.money ? [{}] : [],
    moneyApps: [],
    channels: [],
    underWay: [],
    today: [],
    routines: [],
  }),
}));
vi.mock("../../src/renderer/app/work/use-area", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../src/renderer/app/work/use-area")>();
  return {
    ...actual,
    useArea: (id: Parameters<typeof actual.useArea>[0]) => {
      const view = actual.useArea(id);
      return board.figures
        ? {
            ...view,
            money: {
              figures: [{ book: "grow", amount_cents: 960_000, currency: "USD" }],
              realized: false,
            },
          }
        : view;
    },
  };
});

afterEach(() => {
  board.holds = false;
  board.money = false;
  board.figures = false;
});

const main = () => screen.getByRole("main");
const labels = () =>
  [...main().querySelectorAll("[data-section-label]")].map((label) =>
    (label.textContent ?? "").replace(/[·\d\s]+$/, ""),
  );
const box = () => main().querySelector<HTMLTextAreaElement>("[data-area-box]");

function stuck(engine: FakeEngine, ids: readonly string[]) {
  engine.providers = [...engine.providers, "hubspot" as never];
  for (const id of ids)
    atlasWork(
      engine,
      `hubspot-${id}`,
      {
        title: `HubSpot stopped ${id}`,
        needs_you: true,
        stuck_reason: "HubSpot no longer accepts Atlas's sign-in.",
        stuck_fix: "connect",
        stuck_connector: "hubspot",
        // Stopped on HubSpot, which the engine places in Sales.
        area: "sales",
      },
      { status: "waiting", wait_reason: "connect" },
    );
}

it("on day one says it has nothing yet, holds focus in the box and shows Start something", async () => {
  await open(engineWith(), "Sales");
  expect(await within(main()).findByText("Atlas has nothing to show here yet.")).toBeVisible();
  // With nothing noticed there is no Atlas noticed to head: Tune stands beside the title.
  await within(main()).findByRole("button", { name: "Tune" });
  await waitFor(() => expect(labels()).toEqual(["Start something"]));
  expect(main().textContent).not.toContain("Atlas noticed");
  await waitFor(() => expect(document.activeElement).toBe(box()));
  expect(box()).toHaveAttribute("placeholder", "Ask about a deal, a buyer or who to reach");
  // The box's keycaps are the page's one invitation: no example sentence beside them (A-R3).
  expect(main().querySelectorAll("[data-ask-cue]")).toHaveLength(1);
  expect(main().querySelector("[data-ask-cue]")?.closest("form")).not.toBeNull();
  // No example sentence beside the keys (A-R3): a start's own words are only on its tile (V-R5).
  const outside = [...main().querySelectorAll("*")].filter(
    (el) => !el.closest("[data-start-gallery]") && el.childElementCount === 0,
  );
  expect(outside.map((el) => el.textContent).join(" ")).not.toContain(
    "Anything from buyers in my inbox today",
  );
  expect(main().textContent).not.toMatch(/\bjobs?\b/i);
});

it("draws its parts in the order of A-R1: box, Needs you, Atlas noticed, Start something", async () => {
  const engine = engineWith();
  stuck(engine, ["a"]);
  engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
  await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  await waitFor(() => expect(labels()).toEqual(["Needs you", "Atlas noticed", "Start something"]));
  const form = box()?.closest("form");
  const needs = within(main()).getByText("Needs you");
  expect(form?.compareDocumentPosition(needs)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  // Not day one: nothing takes focus on arrival.
  expect(document.activeElement).not.toBe(box());
});

it("shows two needs at most, what stops Atlas first, then All N at its label", async () => {
  const engine = engineWith();
  stuck(engine, ["a", "b", "c"]);
  const { user } = await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "All 3" });
  // A-R68: the label says it; the account does not say it again.
  expect(main().querySelector("[data-area-account]")).toBeNull();
  expect(labels()[0]).toMatch(/^Needs you/);
  // The rest is `All N` at the label's right end, as Home's, not a row under the list (S-2, F2).
  const all = within(main()).getByRole("button", { name: "All 3" });
  const label = within(main()).getByText("Needs you").closest("div");
  expect(label?.contains(all)).toBe(true);
  expect(within(main()).queryByRole("button", { name: /more in Needs you/ })).toBeNull();
  expect(all).not.toHaveAttribute("data-roving");
  await user.click(all);
  await waitFor(() =>
    expect(screen.queryByRole("heading", { level: 1, name: "Sales" })).toBeNull(),
  );
  expect(screen.getByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
});

// Run 2026-11-13-15-41-19-20: Finance, stopped on one thing, said it had nothing to show while its
// needs were still being read (main's 208acd5b9, restated on the new page).
it("says nothing of the area while its needs are being read, never a false nothing to show", async () => {
  const engine = engineWith();
  engine.handlers["approval.list"] = () => undefined;
  await open(engine, "Finance");
  await within(main()).findByLabelText("Loading");
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
  expect(main().querySelector("[data-area-account]")).toBeNull();
});

it("says nothing of the area while what Atlas did is being read", async () => {
  const engine = engineWith();
  engine.handlers["trail.list"] = () => undefined;
  await open(engine, "Finance");
  await within(within(main()).getByRole("list", { name: "What Atlas does here" })).findByRole(
    "button",
    { name: "Cash for the next 13 weeks" },
  );
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
  // Day one is not judged yet: the box does not take focus and the start chips wait.
  expect(document.activeElement).not.toBe(box());
  expect(main().querySelector("[data-start-chips]")).toBeNull();
});

// Main's 10e544aaa, restated: day one's arrival now puts focus in the box (A-R4), not on a row.
it("on day one, the page picked again in the rail holds focus in the box again, as an arrival does", async () => {
  const { user } = await open(engineWith(), "Finance");
  await waitFor(() => expect(document.activeElement).toBe(box()));
  await railTo(user, "Finance");
  await waitFor(() => expect(document.activeElement).toBe(box()));
});

it("does not repeat Needs you in the account: no sentence and no line with nothing else (A-R68)", async () => {
  const engine = engineWith();
  stuck(engine, ["a"]);
  await open(engine, "Sales");
  await waitFor(() => expect(labels()[0]).toMatch(/^Needs you/));
  // With nothing done this week and no money, there is no account line at all: not the stop,
  // not "nothing to show".
  expect(main().querySelector("[data-area-account]")).toBeNull();
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
});

it("keeps what Atlas did this week once Needs you says the rest (A-R68)", () => {
  expect(accountSentences({ stopped: 1, ready: 2, actsThisWeek: 3, needsShown: true })).toEqual([
    "Atlas did 3 things here this week.",
  ]);
  expect(accountSentences({ stopped: 0, ready: 2, actsThisWeek: 0, needsShown: false })).toEqual([
    "Atlas has 2 things here ready for your yes.",
  ]);
});

it("says nothing is here only beside an empty board, and gives the box no focus then (A-R23)", async () => {
  board.holds = true;
  await open(engineWith(), "Marketing");
  await within(main()).findByText("A read");
  await within(within(main()).getByRole("list", { name: "What Atlas does here" })).findByRole(
    "button",
    { name: "A plan for the quarter" },
  );
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
  // No sentence and no money: the whole account line is not drawn.
  expect(main().querySelector("[data-area-money]")).toBeNull();
  expect(document.activeElement).not.toBe(box());
});

it("draws the work on the left and Start something at the head of the right column, seen on arrival (ESO-170)", async () => {
  board.holds = true;
  const engine = engineWith();
  stuck(engine, ["a"]);
  await open(engine, "Sales");
  const stub = await within(main()).findByText("A read");
  const work = must(main().querySelector("[data-area-work]"));
  const side = must(main().querySelector("[data-area-side]"));
  expect(work.contains(stub)).toBe(true);
  await waitFor(() => expect(work).toHaveTextContent("Needs you"));
  expect(side.querySelector("[data-section-label]")).toHaveTextContent(/^Start something/);
  expect(work.compareDocumentPosition(side)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  // Two columns where both fit; where they don't, the right one wraps under the left, never a
  // sideways scroll: the left grows first and both may shrink to nothing.
  expect(work.parentElement).toHaveClass("flex", "flex-wrap");
  expect(work).toHaveClass("min-w-0", "flex-[999_1_520px]");
  expect(side).toHaveClass("min-w-0", "flex-[1_1_300px]");
  // The starts are offered once: no line of them under the box.
  expect(main().querySelectorAll("[data-start-gallery]")).toHaveLength(1);
  expect(within(main()).queryByRole("button", { name: /^All \d+$/ })).toBeNull();
});

it("on day one draws Start something across the page under the work, as a grid the arrows walk", async () => {
  const { user } = await open(engineWith(), "Sales");
  await waitFor(() => expect(document.activeElement).toBe(box()));
  const gallery = must(main().querySelector<HTMLElement>("[data-start-gallery]"));
  // No right column: the starts take a row of their own under the work, the page's whole width.
  expect(main().querySelector("[data-area-side]")).toBeNull();
  const wide = must(main().querySelector("[data-area-wide]"));
  expect(wide.contains(gallery)).toBe(true);
  expect(wide).toHaveClass("grow", "basis-full");
  expect(must(main().querySelector("[data-area-work]")).compareDocumentPosition(wide)).toBe(
    Node.DOCUMENT_POSITION_FOLLOWING,
  );
  const list = within(gallery).getByRole("list", { name: "What Atlas does here" });
  expect(list).toHaveClass("grid");
  const [first, second] = within(list).getAllByRole("button");
  must(first).focus();
  await user.keyboard("{ArrowRight}");
  expect(document.activeElement).toBe(second);
});

it("draws no dot light on the page, and a need opened in place carries Work's own marker", async () => {
  const engine = engineWith();
  stuck(engine, ["a"]);
  const { user } = await open(engine, "Sales");
  const row = await within(main()).findByRole("button", { name: /HubSpot stopped a/ });
  await user.click(row);
  await waitFor(() => expect(main().querySelector("[data-work-lit]")).not.toBeNull());
  expect(main().querySelector(".dotlight, .dotlight-held, .dotlight-working")).toBeNull();
});

it("never says there is nothing here above what Atlas noticed", async () => {
  const engine = engineWith();
  engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
  await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "Acme pilot has gone quiet." });
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
  // No sentence and no money: the whole account line is not drawn.
  expect(main().querySelector("[data-area-account]")).toBeNull();
});

it("never says there is nothing here above Done", async () => {
  const engine = engineWith();
  // Done a month ago: nothing this week for the account to say.
  engine.trail.records = [
    wireRecord({
      id: "a1",
      kind: "did",
      at: Date.now() / 1000 - 30 * 86_400,
      text: "Sent the recap",
      area: "sales",
    }),
  ];
  await open(engine, "Sales");
  await waitFor(() => expect(labels()).toContain("Done"));
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
  expect(main().querySelector("[data-area-account]")).toBeNull();
});

it("draws the account's words with no orb beside them: Work's pages wear no dots", async () => {
  await open(engineWith(), "Sales");
  const account = await within(main()).findByText("Atlas has nothing to show here yet.");
  expect(account.closest("[data-area-account]")).not.toBeNull();
  expect(main().querySelector("canvas")).toBeNull();
});

it("says nothing is here once, beside an empty board", async () => {
  await open(engineWith(), "Marketing");
  expect(await within(main()).findAllByText("Atlas has nothing to show here yet.")).toHaveLength(1);
  await waitFor(() => expect(document.activeElement).toBe(box()));
});

it("asks for email only when the whole profile is in first run, by Home's own test (R209)", async () => {
  const engine = engineWith({ mail: false });
  engine.discovery = { ...engine.discovery, state: "waiting" };
  await open(engine, "Marketing");
  expect(
    await within(main()).findByText("Connect your email and Atlas starts looking."),
  ).toBeVisible();
  expect(labels()).toEqual([]);
  expect(box()).toBeNull();
});

it("says only that the read failed when what needs the user can't be read (S17)", async () => {
  const engine = engineWith();
  engine.handlers["execution.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  await open(engine, "Finance");
  expect(
    await within(main()).findByText("Atlas couldn't read its finance work. Nothing was changed."),
  ).toBeVisible();
  expect(box()).toBeNull();
  expect(labels()).toEqual([]);
});

it("walks down from the box into the tiles below it with ArrowDown", async () => {
  const { user } = await open(engineWith(), "Operations");
  const first = await within(main()).findByRole("button", { name: "A time that works" });
  await waitFor(() => expect(document.activeElement).toBe(box()));
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(first);
  // The day-one box sits inside the page, before the region the tiles are in.
  expect(first.closest("[role='region']")).toHaveAttribute("aria-label", "Operations");
});

it("asks the engine for none of the methods it does not offer yet (S24)", async () => {
  const engine = engineWith();
  await open(engine, "Sales");
  await within(main()).findByText("Atlas has nothing to show here yet.");
  for (const method of [
    "can.suggestions",
    "area.list",
    "area.brief.get",
    "list.list",
    "open_item.list",
  ])
    expect(engine.calls).not.toContain(method);
  expect(main().querySelector("[role='alert']")).toBeNull();
});

it("says the area's money once: on the Money shelf when it is drawn, else in the account", async () => {
  board.figures = true;
  board.holds = true;
  board.money = true;
  await open(engineWith(), "Finance");
  await within(main()).findByText("Grow $9,600");
  // The shelf says it; the account carries no money, and with nothing else, no line.
  expect(main().querySelector("[data-area-money]")).toBeNull();
  expect(main().querySelector("[data-area-account]")).toBeNull();
});

it("keeps the account's money on a page with no Money shelf", async () => {
  board.figures = true;
  board.holds = true;
  await open(engineWith(), "Sales");
  await within(main()).findByText("A read");
  await waitFor(() => expect(main().querySelector("[data-area-money]")).not.toBeNull());
  expect(main().querySelector("[data-area-money]")).toHaveTextContent("Grow");
});

describe("a press that fills the box brings the box into view (DESIGN-ROUND-START-TILES 7.7, Ruling A)", () => {
  afterEach(() => {
    brought.watch = null;
    vi.unstubAllGlobals();
  });

  /** A rectangle, as the window would lay it out (the test draws no layout). */
  const rect = (top: number, bottom: number) =>
    ({
      top,
      bottom,
      left: 0,
      right: 800,
      width: 800,
      height: bottom - top,
      x: 0,
      y: top,
    }) as DOMRect;

  /** Opens `area`, lays the pane out as 768 px tall and the box's frame at `frame`, and watches
   * what is asked to come into view and every focus of the box. */
  async function opened(area: string, frame: [number, number], engine = engineWith()) {
    const { user } = await open(engine, area);
    await within(main()).findByRole("list", { name: "What Atlas does here" });
    main().getBoundingClientRect = () => rect(0, 768);
    const form = box()?.closest("form") as HTMLElement;
    form.getBoundingClientRect = () => rect(...frame);
    const asked: { element: HTMLElement; smooth: boolean }[] = [];
    brought.watch = (element, smooth) => asked.push({ element, smooth });
    const focus = vi.spyOn(box() as HTMLTextAreaElement, "focus");
    const columns = () => asked.filter(({ element }) => element.matches("[data-page-column]"));
    return { user, asked, columns, focus };
  }

  const ABOVE: [number, number] = [-300, -240];

  it("asks for the page column once, smoothly, after an unfinished key; focus never scrolls", async () => {
    const { user, columns, focus } = await opened("Sales", ABOVE);
    await user.click(within(main()).getByRole("button", { name: "People to sell to" }));
    await waitFor(() => expect(columns()).toHaveLength(1));
    expect(columns()[0]?.smooth).toBe(true);
    expect(columns()[0]?.element).toBe(box()?.closest("[data-page-column]"));
    expect(document.activeElement).toBe(box());
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
  });

  it("does the same for an acting whole key, which fills the box with its sentence", async () => {
    const engine = engineWith();
    engine.providers = [...engine.providers, "hubspot" as never];
    engine.connections.push(connectionView("hubspot-1", { provider: "hubspot", address: "acme" }));
    const { user, columns, focus } = await opened("Sales", ABOVE, engine);
    await user.click(within(main()).getByRole("button", { name: "Quiet big deals chased" }));
    await waitFor(() => expect(columns()).toHaveLength(1));
    expect(columns()[0]?.smooth).toBe(true);
    expect(box()?.value).toMatch(/^In HubSpot, find every deal/);
    expect(document.activeElement).toBe(box());
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
  });

  it("does the same from the keyboard, with Space", async () => {
    const { user, columns } = await opened("Sales", ABOVE);
    // Keyboard-led, as after a Tab: a key that is not lit does nothing from a key (STOP-LINE).
    await user.keyboard("{Tab}");
    within(main()).getByRole("button", { name: "People to sell to" }).focus();
    await user.keyboard(" ");
    await waitFor(() => expect(columns()).toHaveLength(1));
    expect(document.activeElement).toBe(box());
  });

  it("asks without a glide under Reduce Motion", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("reduce"),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const { user, columns } = await opened("Sales", ABOVE);
    await user.click(within(main()).getByRole("button", { name: "People to sell to" }));
    await waitFor(() => expect(columns()).toHaveLength(1));
    expect(columns()[0]?.smooth).toBe(false);
  });

  it("asks for nothing when the box's frame is already whole in view", async () => {
    const { user, columns } = await opened("Sales", [100, 160]);
    await user.click(within(main()).getByRole("button", { name: "People to sell to" }));
    await waitFor(() => expect(document.activeElement).toBe(box()));
    await new Promise((done) => setTimeout(done, 50));
    expect(columns()).toEqual([]);
  });

  it("asks for nothing for a key that starts at once", async () => {
    const { user, columns } = await opened("Sales", ABOVE);
    await user.click(within(main()).getByRole("button", { name: "Will you hit the quarter" }));
    await new Promise((done) => setTimeout(done, 50));
    expect(columns()).toEqual([]);
  });
});
