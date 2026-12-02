// The start chips (FIX-SPEC-AREAS A-R24, fix round item 3): one line under the box on a full page,
// in A-R12's order (pinned first), only starts that can run, five at most, then `All N`, which
// takes focus to `Start something`; a chip does what its tile does, so an acting starter fills the
// box and starts nothing; none on day one or under 600 px of window height; one ask cue still.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { AREAS } from "../../src/renderer/app/work/areas";
import { atlasWork } from "./fake-atlas-work";
import { connectionView } from "./fake-connections";
import type { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineWith, open, quiet } from "./work-fixtures";

/** A window `height` px tall, as the page's media queries see it. */
function windowOf(height: number) {
  vi.stubGlobal("matchMedia", (query: string) => {
    const max = /max-height: (\d+)px/.exec(query);
    return {
      matches: max ? height <= Number(max[1]) : false,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    };
  });
}
afterEach(() => vi.unstubAllGlobals());

const main = () => screen.getByRole("main");
const row = () => main().querySelector<HTMLElement>("[data-start-chips]");
const chips = () =>
  [...(row()?.querySelectorAll<HTMLElement>("[data-start-chip]") ?? [])].map(
    (chip) => chip.textContent,
  );
const gallery = () => within(main()).getByRole("list", { name: "What Atlas does here" });
const box = () => main().querySelector<HTMLTextAreaElement>("[data-area-box]");
const said = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "prompt.submit" ? [(request.params as { text: string }).text] : [],
  );

/** A page that is not day one: one thing Atlas is stopped on, in the area of `app`'s kind
 * (`hubspot` places it on Sales, `stripe` on Finance). */
function full(engine: FakeEngine, app = "hubspot") {
  engine.providers = [...engine.providers, app as never];
  atlasWork(
    engine,
    `${app}-a`,
    {
      title: `${app} stopped`,
      needs_you: true,
      stuck_reason: "The app no longer accepts Atlas's sign-in.",
      stuck_fix: "connect",
      stuck_connector: app,
    },
    { status: "waiting", wait_reason: "connect" },
  );
  return engine;
}

it("draws five starts that can run, in A-R12's order, then All N, under the box", async () => {
  await open(full(engineWith()), "Sales");
  await waitFor(() => expect(row()).not.toBeNull());
  const gallery = within(main()).getByRole("list", { name: "What Atlas does here" });
  const tiles = [...gallery.querySelectorAll<HTMLElement>("[data-starter-tile]")];
  const canRun = tiles.filter((tile) => tile.getAttribute("aria-disabled") !== "true");
  expect(chips()).toHaveLength(5);
  // A-R12's order (nothing pinned, new or used here: the table's), not `All`'s dealt order (W-1).
  const sales = AREAS.find((area) => area.id === "sales")?.starters.map((one) => one.title) ?? [];
  const runnable = canRun.map((tile) => tile.getAttribute("aria-label") ?? "");
  expect(chips()).toEqual(sales.filter((title) => runnable.includes(title)).slice(0, 5));
  expect(
    within(row() as HTMLElement).getByRole("button", { name: `All ${tiles.length}` }),
  ).toBeVisible();
  // Directly under the box, before Needs you.
  const form = box()?.closest("form");
  expect(form?.compareDocumentPosition(row() as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  const needs = main().querySelector("[data-section-label]");
  expect(needs?.textContent).toMatch(/^Needs you/);
  expect((row() as HTMLElement).compareDocumentPosition(needs as Node)).toBe(
    Node.DOCUMENT_POSITION_FOLLOWING,
  );
  // Still one invitation on the page.
  expect(main().querySelectorAll("[data-ask-cue]")).toHaveLength(1);
});

it("leads with a pinned start, and never draws one that needs an app", async () => {
  const { user } = await open(full(engineWith()), "Sales");
  await waitFor(() => expect(row()).not.toBeNull());
  const waiting = [...gallery().querySelectorAll<HTMLElement>("[data-starter-tile]")]
    .filter((tile) => tile.getAttribute("aria-disabled") === "true")
    .map((tile) => tile.getAttribute("aria-label"));
  expect(waiting.length).toBeGreaterThan(0);
  const pinned = waiting[0] ?? "";
  // Pinned, a start that needs an app still waits at the gallery's end, never in the row.
  const tile = within(gallery()).getByRole("button", { name: pinned });
  // Keyboard-led, as after a Tab: a key that is not lit does nothing from a key (STOP-LINE).
  await user.keyboard("{Tab}");
  tile.focus();
  await user.keyboard("p");
  for (const name of waiting) expect(chips()).not.toContain(name);
  const last = within(gallery()).getByRole("button", { name: "A call written up" });
  last.focus();
  await user.keyboard("p");
  await waitFor(() => expect(chips()[0]).toBe("A call written up"));
});

it("takes focus to Start something with All N", async () => {
  const { user } = await open(full(engineWith()), "Sales");
  await waitFor(() => expect(row()).not.toBeNull());
  await user.click(within(row() as HTMLElement).getByRole("button", { name: /^All \d+$/ }));
  const gallery = within(main()).getByRole("list", { name: "What Atlas does here" });
  expect(gallery.contains(document.activeElement)).toBe(true);
});

it("fills the box from an acting starter's chip and starts nothing until Return", async () => {
  const engine = full(engineWith());
  engine.connections.push(connectionView("hubspot-1", { provider: "hubspot", address: "acme" }));
  const { user } = await open(engine, "Sales");
  await waitFor(() => expect(row()).not.toBeNull());
  // Pin it so it is a chip whatever the order.
  const tile = await within(gallery()).findByRole("button", { name: "Quiet big deals chased" });
  // Keyboard-led, as after a Tab: a key that is not lit does nothing from a key (STOP-LINE).
  await user.keyboard("{Tab}");
  tile.focus();
  await user.keyboard("p");
  await waitFor(() => expect(chips()[0]).toBe("Quiet big deals chased"));
  const chip = (row() as HTMLElement).querySelector<HTMLElement>("[data-start-chip]");
  await user.click(chip as HTMLElement);
  await waitFor(() => expect(document.activeElement).toBe(box()));
  expect(box()?.value).toMatch(/^In HubSpot, find every deal over \$50k/);
  expect(said(engine)).toEqual([]);
  expect(engine.calls).not.toContain("session.create");
});

it("is not drawn on day one: the gallery is already under the box", async () => {
  await open(engineWith(), "Sales");
  await within(main()).findByRole("button", { name: "People to sell to" });
  await waitFor(() => expect(document.activeElement).toBe(box()));
  expect(row()).toBeNull();
});

it("is not drawn under 600 px of window height", async () => {
  windowOf(560);
  await open(full(engineWith()), "Sales");
  await waitFor(() =>
    expect(main().querySelector("[data-section-label]")?.textContent).toMatch(/^Needs you/),
  );
  await within(main()).findByRole("button", { name: "Who decides on a deal" });
  expect(row()).toBeNull();
});

it("draws each chip as a small key: the Button's `start` variant, the start's own glyph at 16 px (2.3)", async () => {
  await open(full(engineWith()), "Sales");
  await waitFor(() => expect(row()).not.toBeNull());
  const rows = AREAS.flatMap((area) => area.starters);
  for (const chip of row()?.querySelectorAll<HTMLElement>("[data-start-chip]") ?? []) {
    // The variant owns the look (chalk, no edge, ink; the glyph's ink-2); the call site says only
    // where it sits.
    expect(chip).toHaveAttribute("data-variant", "start");
    expect(chip.className).not.toMatch(/--btn-|(^|\s)(bg|text|shadow)-/);
    const title = chip.textContent ?? "";
    const own = rows.find((one) => one.title === title)?.mark;
    const glyph = chip.querySelector("svg");
    // Restated (2.3): was its kind's glyph in ink-3 at the call site; now the start's own.
    expect(glyph).toHaveAttribute("data-icon", own);
    expect(glyph).toHaveAttribute("width", "16");
    expect(glyph?.getAttribute("class") ?? "").not.toMatch(/text-ink/);
  }
  expect(row()?.querySelector("[data-start-chips-all]")).toHaveAttribute("data-variant", "ghost");
});

it("after a pointer press of All N, focus rests on the keys' list, where Return, Space and p do nothing (S-72 ruling 1)", async () => {
  const engine = full(engineWith());
  const { user } = await open(engine, "Sales");
  await waitFor(() => expect(row()).not.toBeNull());
  const before = chips();
  await user.click(within(row() as HTMLElement).getByRole("button", { name: /^All \d+$/ }));
  await waitFor(() => expect(document.activeElement).toBe(gallery()));
  expect(gallery().tabIndex).toBe(-1);
  expect(document.documentElement.dataset.keyboard).toBeUndefined();
  expect(gallery().querySelector(".raise")).toBeNull();
  await user.keyboard("{Enter}");
  await user.keyboard(" ");
  await user.keyboard("p");
  expect(said(engine)).toEqual([]);
  expect(box()?.value ?? "").toBe("");
  expect(chips()).toEqual(before);
  expect(document.activeElement).toBe(gallery());
});

it("after a pointer press of All N, Tab lands on the first key and draws its ring, raise and pin key together (S-72 ruling 1)", async () => {
  const { user } = await open(full(engineWith()), "Sales");
  await waitFor(() => expect(row()).not.toBeNull());
  await user.click(within(row() as HTMLElement).getByRole("button", { name: /^All \d+$/ }));
  await waitFor(() => expect(document.activeElement).toBe(gallery()));
  const first = gallery().querySelector<HTMLElement>("[data-starter-tile]");
  await user.keyboard("{Tab}");
  expect(document.activeElement).toBe(first);
  expect(document.documentElement.dataset.keyboard).toBe("");
  await waitFor(() => expect(first).toHaveClass("raise"));
  expect(
    within(first?.closest("li") as HTMLElement).getByRole("button", { name: "Pin" }),
  ).toBeVisible();
});

// H16 (DESIGN-ROUND-START-TILES 10.7; A-KEYS-10 ruling 1): a walking key pressed on the keys' list
// itself is the list's own. The four arrows and Home land on the list's stop, End on the last key,
// lit, alone; the key's default is prevented, so the page does not move.
describe.each([
  ["ArrowDown", "first"],
  ["ArrowRight", "first"],
  ["ArrowUp", "first"],
  ["ArrowLeft", "first"],
  ["Home", "first"],
  ["End", "last"],
] as const)("after a pointer press of All N, %s on the keys' list (H16)", (key, lands) => {
  it(`lands on the ${lands} key, lit alone, its default prevented`, async () => {
    const { user } = await open(full(engineWith()), "Sales");
    await waitFor(() => expect(row()).not.toBeNull());
    await user.click(within(row() as HTMLElement).getByRole("button", { name: /^All \d+$/ }));
    await waitFor(() => expect(document.activeElement).toBe(gallery()));
    const keys = [...gallery().querySelectorAll<HTMLElement>("[data-roving]")];
    const target = lands === "first" ? keys[0] : keys.at(-1);
    // fireEvent returns false when a handler prevented the key's default.
    expect(fireEvent.keyDown(gallery(), { key, code: key })).toBe(false);
    expect(document.activeElement).toBe(target);
    await waitFor(() => expect(target).toHaveClass("raise"));
    expect(gallery().querySelectorAll("[data-tile-cell].raise")).toHaveLength(1);
    // A start shows its pin key lit; a connect key, which can end the list, has none.
    if (target?.hasAttribute("data-starter-tile"))
      expect(
        within(target.closest("li") as HTMLElement).getByRole("button", { name: "Pin" }),
      ).toBeVisible();
  });
});

it("All N pressed from the keyboard takes focus to the first key, lit", async () => {
  const { user } = await open(full(engineWith()), "Sales");
  await waitFor(() => expect(row()).not.toBeNull());
  const all = within(row() as HTMLElement).getByRole("button", { name: /^All \d+$/ });
  // A Tab first makes the window keyboard-led; then the key is pressed with Space.
  await user.keyboard("{Tab}");
  all.focus();
  await user.keyboard(" ");
  const first = gallery().querySelector<HTMLElement>("[data-starter-tile]");
  await waitFor(() => expect(document.activeElement).toBe(first));
  await waitFor(() => expect(first).toHaveClass("raise"));
});

/** A page that is not day one with one `Atlas noticed` card drawn above the gallery, so the page's
 * grid holds a row before `Start something`. */
const NOTICED = "Acme pilot has gone quiet: you and Priya Shah were last in touch 23 days ago.";
function fullWithNoticed() {
  const engine = full(engineWith());
  engine.work.suggestions = [quiet("deals-gone-cold", NOTICED)];
  return engine;
}

/** Sales with the noticed card above the gallery, drawn; the page grid's first rows are above it. */
async function salesWithNoticed() {
  const opened = await open(fullWithNoticed(), "Sales");
  const card = await within(main()).findByRole("button", { name: NOTICED });
  await waitFor(() => expect(row()).not.toBeNull());
  expect(card).toHaveAttribute("data-noticed-tile");
  // The page's one roving list holds rows before the gallery's.
  const page = gallery().closest<HTMLElement>("[data-roving-list]");
  const first = page?.querySelector<HTMLElement>("[data-roving]");
  expect(first).toBeTruthy();
  expect(gallery().contains(first ?? null)).toBe(false);
  return { ...opened, card };
}

// H16 with rows above the gallery: after `All N` by the pointer, a walking key on the keys' list is
// the list's own and lands inside it, never on the noticed card above: the arrows and Home on its
// first key, End on its last, lit alone, the default prevented.
describe.each([
  ["ArrowDown", "first"],
  ["ArrowRight", "first"],
  ["ArrowUp", "first"],
  ["ArrowLeft", "first"],
  ["Home", "first"],
  ["End", "last"],
] as const)(
  "with a noticed card above, after a pointer press of All N, %s on the keys' list",
  (key, lands) => {
    it(`lands on the gallery's ${lands} key, lit alone, its default prevented, never on the card`, async () => {
      const { user, card } = await salesWithNoticed();
      const took: Element[] = [];
      const seen = (event: FocusEvent) => void took.push(event.target as Element);
      document.addEventListener("focusin", seen);
      try {
        await user.click(within(row() as HTMLElement).getByRole("button", { name: /^All \d+$/ }));
        await waitFor(() => expect(document.activeElement).toBe(gallery()));
        const keys = [...gallery().querySelectorAll<HTMLElement>("[data-roving]")];
        const target = lands === "first" ? keys[0] : keys.at(-1);
        expect(fireEvent.keyDown(gallery(), { key, code: key })).toBe(false);
        expect(document.activeElement).toBe(target);
        await waitFor(() => expect(target).toHaveClass("raise"));
        expect(gallery().querySelectorAll("[data-tile-cell].raise")).toHaveLength(1);
        expect(took).not.toContain(card);
      } finally {
        document.removeEventListener("focusin", seen);
      }
    });
  },
);

// The seam, pinned: after `All N` by the pointer, Home on the keys' list is the list's own (its
// first key); Home again, now on a key, is the page grid's (the noticed card above).
it("with a noticed card above, after All N, Home lands on the first key, and Home on that key on the card", async () => {
  const { user } = await salesWithNoticed();
  await user.click(within(row() as HTMLElement).getByRole("button", { name: /^All \d+$/ }));
  await waitFor(() => expect(document.activeElement).toBe(gallery()));
  const first = gallery().querySelector<HTMLElement>("[data-roving]");
  expect(fireEvent.keyDown(gallery(), { key: "Home", code: "Home" })).toBe(false);
  expect(document.activeElement).toBe(first);
  await waitFor(() => expect(first).toHaveClass("raise"));
  expect(gallery().querySelectorAll("[data-tile-cell].raise")).toHaveLength(1);
  expect(fireEvent.keyDown(first as HTMLElement, { key: "Home", code: "Home" })).toBe(false);
  const card = within(main()).getByRole("button", { name: NOTICED });
  expect(document.activeElement).toBe(card);
  await waitFor(() => expect(card).toHaveClass("raise"));
  expect(gallery().querySelectorAll("[data-tile-cell].raise")).toHaveLength(0);
});

/** main's menu, as the window hears it: `send` plays an item chosen (Command-[ is "back"). */
function fakeMenu() {
  let listener: (cmd: MenuCommand) => void = () => undefined;
  return {
    send: (cmd: MenuCommand) => act(() => listener(cmd)),
    menu: {
      onCommand: (l: (cmd: MenuCommand) => void) => {
        listener = l;
        return () => {
          listener = () => undefined;
        };
      },
      setUndo: () => undefined,
      setNav: () => undefined,
      setGo: () => undefined,
    },
  };
}

// After a come-back made by a key, the start left is lit, and Home and End on a key walk to the ends
// of the page's grid, as on any roving list; with nothing above, the first key: Home the first key,
// lit alone, its default prevented; End the last.
describe.each([
  ["Home", "first"],
  ["End", "last"],
] as const)("back by Command-[ to a start left by the pointer, then %s", (key, lands) => {
  it(`lands on the ${lands} key, lit alone, its default prevented`, async () => {
    const { send, menu } = fakeMenu();
    const { user } = await openMainWindow({ engine: full(engineWith()), bridge: { menu } });
    await railTo(user, "Sales");
    await waitFor(() => expect(row()).not.toBeNull());
    const left = within(gallery()).getByRole("button", { name: "Accounts sorted into tiers" });
    expect(gallery().querySelector("[data-starter-tile]")).not.toBe(left);
    await user.click(left);
    await railTo(user, "Calendar");
    await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
    send("back");
    const again = await within(await screen.findByRole("region", { name: "Sales" })).findByRole(
      "button",
      { name: "Accounts sorted into tiers" },
    );
    await waitFor(() => expect(document.activeElement).toBe(again));
    await waitFor(() => expect(again).toHaveClass("raise"));
    const keys = [...gallery().querySelectorAll<HTMLElement>("[data-roving]")];
    const target = lands === "first" ? keys[0] : keys.at(-1);
    // fireEvent returns false when a handler prevented the key's default.
    expect(fireEvent.keyDown(again, { key, code: key })).toBe(false);
    expect(document.activeElement).toBe(target);
    await waitFor(() => expect(target).toHaveClass("raise"));
    expect(gallery().querySelectorAll("[data-tile-cell].raise")).toHaveLength(1);
  });
});

// The same with a noticed card above the gallery: on a key, Home and End are the page grid's own
// ends, as the arrows already cross from the starts to the cards above (a pin of today's rule).
it("back by Command-[ to a start left by the pointer, a noticed card above: Home lands on the card, End on the gallery's last key", async () => {
  const { send, menu } = fakeMenu();
  const { user } = await openMainWindow({ engine: fullWithNoticed(), bridge: { menu } });
  await railTo(user, "Sales");
  await within(main()).findByRole("button", { name: NOTICED });
  await waitFor(() => expect(row()).not.toBeNull());
  await user.click(within(gallery()).getByRole("button", { name: "Accounts sorted into tiers" }));
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  send("back");
  const again = await within(await screen.findByRole("region", { name: "Sales" })).findByRole(
    "button",
    { name: "Accounts sorted into tiers" },
  );
  await waitFor(() => expect(document.activeElement).toBe(again));
  expect(fireEvent.keyDown(again, { key: "Home", code: "Home" })).toBe(false);
  // The page drew anew on the come-back, so the card is found again.
  const card = within(main()).getByRole("button", { name: NOTICED });
  expect(document.activeElement).toBe(card);
  await waitFor(() => expect(card).toHaveClass("raise"));
  expect(gallery().querySelectorAll("[data-tile-cell].raise")).toHaveLength(0);
  const keys = [...gallery().querySelectorAll<HTMLElement>("[data-roving]")];
  expect(fireEvent.keyDown(card, { key: "End", code: "End" })).toBe(false);
  expect(document.activeElement).toBe(keys.at(-1));
  await waitFor(() => expect(keys.at(-1)).toHaveClass("raise"));
  expect(gallery().querySelectorAll("[data-tile-cell].raise")).toHaveLength(1);
});
