// An area's page.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { connectionView } from "./fake-connections";
import { atlasWork } from "./fake-atlas-work";
import type { FakeEngine } from "./fake-engine";
import { accountSentences } from "../../src/renderer/app/work/work-words";
import { engineWith, open, quiet, areaBox } from "./work-fixtures";
import { wireRecord } from "./fake-trail-engine";
import { must } from "./board-fixtures";
import { reachAtlas } from "./open-main-window";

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
  [...main().querySelectorAll<HTMLElement>("[data-walk-stop]")].map(
    (stop) => stop.dataset.walkStop ?? "",
  );
const box = areaBox;

function stuck(engine: FakeEngine, ids: readonly string[]) {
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
        // Stopped on HubSpot, which the engine places in Sales.
        area: "sales",
      },
      { status: "waiting", wait_reason: "connect" },
    );
}

it("on day one says it has nothing yet, leaves the cursor out of the box and shows Start something with no Tune", async () => {
  await open(engineWith(), "Sales");
  expect(await within(main()).findByText("Atlas has nothing to show here yet.")).toBeVisible();
  expect(within(main()).queryByRole("button", { name: "Tune" })).toBeNull();
  await waitFor(() => expect(labels()).toEqual(["Start something"]));
  expect(main().textContent).not.toContain("Atlas noticed");
  // The box is away until it is reached for.
  expect(box()).toBeNull();
  const outside = [...main().querySelectorAll("*")].filter(
    (el) => !el.closest("[data-start-gallery]") && el.childElementCount === 0,
  );
  expect(outside.map((el) => el.textContent).join(" ")).not.toContain(
    "Anything from buyers in my inbox today",
  );
  expect(main().textContent).not.toMatch(/\bjobs?\b/i);
});

it("draws its lane in order: what waits, Atlas noticed, Start something, then Apps, the box put away", async () => {
  const engine = engineWith();
  stuck(engine, ["a"]);
  engine.work.suggestions = [quiet("deals-gone-cold", "Acme pilot has gone quiet.")];
  await open(engine, "Sales");
  await within(main()).findByText("Acme pilot has gone quiet.");
  await waitFor(() =>
    expect(labels()).toEqual(["1 blocked", "Atlas noticed", "Start something", "Apps for Sales"]),
  );
  expect(box()).toBeNull();
});

it("shows six needs at most, what stops Atlas first, then All N at its label", async () => {
  const engine = engineWith();
  stuck(engine, ["a", "b", "c", "d", "e", "f", "g"]);
  const { user } = await open(engine, "Sales");
  await within(main()).findByRole("button", { name: "All 7" });
  expect(main().querySelector("[data-area-account]")).toBeNull();
  expect(labels()[0]).toBe("7 blocked");
  const all = within(main()).getByRole("button", { name: "All 7" });
  const label = within(main()).getByText("7 blocked").closest("div");
  expect(label?.contains(all)).toBe(true);
  expect(within(main()).queryByRole("button", { name: /more in Needs you/ })).toBeNull();
  expect(all).not.toHaveAttribute("data-roving");
  await user.click(all);
  await waitFor(() =>
    expect(screen.queryByRole("heading", { level: 1, name: "Sales" })).toBeNull(),
  );
  expect(screen.getByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
});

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
  await within(within(main()).getByRole("group", { name: "What Atlas does here" })).findByRole(
    "button",
    { name: "Cash for the next 13 weeks" },
  );
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
  expect(box()).toBeNull();
  expect(main().querySelector("[data-start-chips]")).toBeNull();
});

it("does not repeat Needs you in the account: no sentence and no line with nothing else", async () => {
  const engine = engineWith();
  stuck(engine, ["a"]);
  await open(engine, "Sales");
  await waitFor(() => expect(labels()[0]).toBe("1 blocked"));
  expect(main().querySelector("[data-area-account]")).toBeNull();
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
});

it("keeps what Atlas did this week once Needs you says the rest", () => {
  expect(accountSentences({ stopped: 1, ready: 2, actsThisWeek: 3, needsShown: true })).toEqual([
    "3 done this week",
  ]);
  expect(accountSentences({ stopped: 0, ready: 2, actsThisWeek: 0, needsShown: false })).toEqual([
    "Atlas has 2 things here ready for your yes.",
  ]);
});

it("says nothing is here only beside an empty board, and gives the box no focus then", async () => {
  board.holds = true;
  await open(engineWith(), "Marketing");
  await within(main()).findByText("A read");
  await within(within(main()).getByRole("group", { name: "What Atlas does here" })).findByRole(
    "button",
    { name: "A plan for the quarter" },
  );
  expect(within(main()).queryByText("Atlas has nothing to show here yet.")).toBeNull();
  expect(main().querySelector("[data-area-money]")).toBeNull();
  expect(box()).toBeNull();
});

it("draws what needs the user, then the area's board, then what can be started, on one lane", async () => {
  board.holds = true;
  const engine = engineWith();
  stuck(engine, ["a"]);
  await open(engine, "Sales");
  const stub = await within(main()).findByText("A read");
  const lane = must(main().querySelector("[data-walk-lane]"));
  await waitFor(() => expect(labels()).toEqual(["1 blocked", "Start something", "Apps for Sales"]));
  const gallery = must(main().querySelector("[data-start-gallery]"));
  expect(lane.contains(stub)).toBe(true);
  expect(gallery.compareDocumentPosition(stub)).toBe(Node.DOCUMENT_POSITION_PRECEDING);
  expect(main().querySelectorAll("[data-start-gallery]")).toHaveLength(1);
});

it("on day one draws Start something in columns the arrows walk", async () => {
  const { user } = await open(engineWith(), "Sales");
  await within(main()).findByRole("button", { name: "People to sell to" });
  const gallery = must(main().querySelector<HTMLElement>("[data-start-gallery]"));
  const list = within(gallery).getByRole("group", { name: "What Atlas does here" });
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
  await within(main()).findByText("Acme pilot has gone quiet.");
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

it("says when Atlas did each thing under Done on the user's own clock, not this computer's", async () => {
  const engine = engineWith();
  engine.rep.timezone = { name: "Pacific/Auckland", device_id: null }; // allow-word: rep
  engine.trail.records = [
    wireRecord({
      id: "a1",
      kind: "did",
      at: Date.UTC(2026, 10, 2, 6, 35) / 1000,
      text: "Sent the recap",
      area: "sales",
    }),
  ];
  await open(engine, "Sales");
  const row = await within(main()).findByRole("button", { name: /^Sent the recap/ });
  await waitFor(() => expect(row).toHaveTextContent("7:35 pm"));
  expect(row).not.toHaveTextContent("6:35 am");
});

it("draws the account's words with no orb and no picture beside them", async () => {
  await open(engineWith(), "Sales");
  const account = await within(main()).findByText("Atlas has nothing to show here yet.");
  expect(account.closest("[data-area-account]")).not.toBeNull();
  const drawn = [...main().querySelectorAll("canvas")].filter(
    (one) => !one.closest("[data-orb-seat]"),
  );
  expect(drawn).toEqual([]);
});

it("says nothing is here once, beside an empty board", async () => {
  await open(engineWith(), "Marketing");
  expect(await within(main()).findAllByText("Atlas has nothing to show here yet.")).toHaveLength(1);
  expect(box()).toBeNull();
});

it("asks for email only when the whole profile is in first run, by Home's own test", async () => {
  const engine = engineWith({ mail: false });
  engine.discovery = { ...engine.discovery, state: "waiting" };
  await open(engine, "Marketing");
  expect(
    await within(main()).findByText("Connect your email and Atlas starts looking."),
  ).toBeVisible();
  expect(labels()).toEqual(["Start something"]);
  reachAtlas();
  expect(box()).toHaveFocus();
});

it("says only that the read failed when what needs the user can't be read", async () => {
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
  reachAtlas();
  await user.click(must(box()));
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(first);
  expect(first.closest("[role='region']")).toHaveAttribute("aria-label", "Operations");
});

it("asks the engine for none of the methods it does not offer yet", async () => {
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
  expect(main().querySelector("[data-area-money]")).toBeNull();
  expect(main().querySelector("[data-area-account]")).toBeNull();
});

it("keeps the account's money on a page with no Money shelf", async () => {
  board.figures = true;
  board.holds = true;
  await open(engineWith(), "Sales");
  await within(main()).findByText("A read");
  await waitFor(() => expect(main().querySelector("[data-area-money]")).not.toBeNull());
  expect(main().querySelector("[data-area-money]")).toHaveTextContent("$9,600 to earn");
});

describe("a press that fills the box opens it over the page", () => {
  async function opened(engine = engineWith()) {
    const { user } = await open(engine, "Sales");
    await within(main()).findByRole("group", { name: "What Atlas does here" });
    const { focus } = HTMLElement.prototype;
    const scrolled: Element[] = [];
    const watched = vi.spyOn(HTMLElement.prototype, "focus").mockImplementation(function (
      this: HTMLElement,
      options?: FocusOptions,
    ) {
      if (this === box() && !options?.preventScroll) scrolled.push(this);
      focus.call(this, options);
    });
    onTestFinished(() => watched.mockRestore());
    return { user, scrolled };
  }

  it("an unfinished key's: the cursor is in it, and the page never scrolls to it", async () => {
    const { user, scrolled } = await opened();
    expect(box()?.closest("[data-open]") ?? null).toBeNull();
    await user.click(within(main()).getByRole("button", { name: "People to sell to" }));
    await waitFor(() => expect(box()).toHaveFocus());
    expect(box()).toBeVisible();
    expect(scrolled).toEqual([]);
  });

  it("an acting whole key's, with its sentence in it", async () => {
    const engine = engineWith();
    engine.providers = [...engine.providers, "hubspot" as never];
    engine.connections.push(connectionView("hubspot-1", { provider: "hubspot", address: "acme" }));
    const { user } = await opened(engine);
    await user.click(within(main()).getByRole("button", { name: "Quiet big deals chased" }));
    await waitFor(() => expect(box()).toHaveFocus());
    expect(box()?.value).toMatch(/^In HubSpot, find every deal/);
    expect(box()?.selectionStart).toBe(box()?.value.length);
  });

  it("from the keyboard too, with Space", async () => {
    const { user } = await opened();
    await user.keyboard("{Tab}");
    within(main()).getByRole("button", { name: "People to sell to" }).focus();
    await user.keyboard(" ");
    await waitFor(() => expect(box()).toHaveFocus());
    expect(box()).toHaveValue("");
  });

  it("not for a key that starts at once", async () => {
    const { user } = await opened();
    await user.click(within(main()).getByRole("button", { name: "Will you hit the quarter" }));
    await new Promise((done) => setTimeout(done, 50));
    expect(box()?.closest("[data-open]") ?? null).toBeNull();
  });
});

it("with nothing at all to show or start, says so once with one thing to ask", async () => {
  const engine = engineWith();
  engine.skills.entries = [];
  const { user } = await open(engine, "Marketing");
  expect(await within(main()).findByText("Nothing in Marketing yet")).toBeVisible();
  expect(labels()).toEqual([]);
  await user.click(within(main()).getByRole("button", { name: "Ask what Atlas can do here" }));
  await waitFor(() =>
    expect(engine.requests.some((one) => one.method === "prompt.submit")).toBe(true),
  );
});
