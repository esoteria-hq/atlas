// T5 (A-HELD-4 ruling 2): on a come-back, Rule C.6 wins over exception 9. An area page on its day
// one, left on a start that is not its first, and come back to with nothing touched: focus is on
// the start that was left, not in the box, where the arrival would otherwise put it (exception 9's
// place on the area pages).
import { QueryClient } from "@tanstack/react-query";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { act } from "react";
import { expect, it, vi } from "vitest";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { AREAS } from "../../src/renderer/app/work/areas";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

/** The area page's box, where day one puts focus. */
const box = () => screen.getByRole("main").querySelector<HTMLTextAreaElement>("[data-area-box]");

/** main's menu, as the window hears it: `send` plays an item chosen (⌘[ is "back"). */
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

it("Sales on its day one, left on a start not its first and come back to with ⌘[, has focus on that start", async () => {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  const { send, menu } = fakeMenu();
  const { user } = await openMainWindow({ engine, bridge: { menu } });
  await railTo(user, "Sales");
  const page = within(await screen.findByRole("region", { name: "Sales" }));
  // Day one: the box takes focus as the page arrives (exception 9's place on the area pages).
  await page.findByRole("button", { name: "People to sell to" });
  await waitFor(() => expect(box()).toHaveFocus());
  act(() => page.getByRole("button", { name: "A note to someone you know" }).focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  send("back");
  const again = within(await screen.findByRole("region", { name: "Sales" }));
  const left = await again.findByRole("button", { name: "A note to someone you know" });
  await frame();
  await frame();
  expect(document.activeElement).toBe(left);
});

// Note four (A-KEYS-8 ruling 4), on main where exception 9's arrival is the first start (the box
// on the area stack): when the start that was left is no longer listed, focus goes to exception
// 9's place once the starts have drawn without it, only if focus is still free, and never to the
// start now at the old place; if he has put focus anywhere since, nothing moves.
async function backWithTheStartLeftGone(moveFirst: boolean) {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  const { send, menu } = fakeMenu();
  const clients = vi.spyOn(QueryClient.prototype, "mount");
  const { user } = await openMainWindow({ engine, bridge: { menu } });
  const queries = clients.mock.contexts.at(-1) as QueryClient;
  clients.mockRestore();
  await railTo(user, "Sales");
  const page = within(await screen.findByRole("region", { name: "Sales" }));
  // Day one on the area pages: the box takes focus as the page arrives (exception 9's place).
  await page.findByRole("button", { name: "People to sell to" });
  await waitFor(() => expect(box()).toHaveFocus());
  const starts = () =>
    within(screen.getByRole("region", { name: "Sales" }))
      .getAllByRole("button")
      .filter((key) => key.matches("[data-roving]"));
  const left = page.getByRole("button", { name: "A note to someone you know" });
  const at = starts().indexOf(left);
  act(() => left.focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  // Calendar has arrived: focus rests on its main, not on the rail key that opened it.
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
  // While Calendar shows, the start he left stops being listed: its skill is gone.
  const gone = AREAS.flatMap((area) => area.starters).find(
    (s) => s.title === "A note to someone you know",
  )?.skill;
  engine.skills.entries = engine.skills.entries.filter((entry) => entry.name !== gone);
  act(() => queries.removeQueries({ queryKey: ["skills"] }));
  const rail = within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
    name: "Routines",
  });
  const flagBefore = document.documentElement.dataset.keyboard;
  send("back");
  if (moveFirst) act(() => rail.focus());
  const again = within(await screen.findByRole("region", { name: "Sales" }));
  await again.findByRole("button", { name: "People to sell to" });
  expect(again.queryByRole("button", { name: "A note to someone you know" })).toBeNull();
  return { at, starts, rail, flagBefore };
}

it("Sales on its day one, come back to after the start left stopped being listed: the box, never the start at the old place", async () => {
  const { at, starts, flagBefore } = await backWithTheStartLeftGone(false);
  const atOldPlace = starts()[at];
  for (const ms of [40, 2600]) {
    await act(() => new Promise<void>((done) => setTimeout(done, ms === 40 ? 40 : 2600 - 40)));
    expect(document.activeElement).not.toBe(atOldPlace);
    expect(document.activeElement).toBe(box());
  }
  // The box's focus is not a shown one: the keyboard flag is as it was before the come-back.
  expect(document.documentElement.dataset.keyboard).toBe(flagBefore);
});

it("the same come-back with focus moved to the rail meanwhile: nothing moves", async () => {
  const { rail } = await backWithTheStartLeftGone(true);
  await act(() => new Promise<void>((done) => setTimeout(done, 2600)));
  expect(document.activeElement).toBe(rail);
});

// The old case of "nothing moves", restated (A-KEYS-16 ruling 4). It pressed back while focus was
// still on the rail key that had opened Calendar, before Calendar's arrival frame had run (that
// frame is what moves focus off the rail key and onto Calendar's main; the back cancels it). So the
// rail key is what held focus at the page change back to Sales, the user never moved focus after
// it, and by the one rule focus is free: exception 9's place takes it, the box on the area pages. Whether that frame ran
// first was a race in the old test (its waitFor resolved at once or after one poll); here the back
// comes in the same task as the click, so the frame never runs, every time.
it("back pressed before Calendar arrived, focus still on the rail key that opened it: the box takes focus (exception 9)", async () => {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  const { send, menu } = fakeMenu();
  const clients = vi.spyOn(QueryClient.prototype, "mount");
  const { user } = await openMainWindow({ engine, bridge: { menu } });
  const queries = clients.mock.contexts.at(-1) as QueryClient;
  clients.mockRestore();
  await railTo(user, "Sales");
  const page = within(await screen.findByRole("region", { name: "Sales" }));
  await page.findByRole("button", { name: "People to sell to" });
  await waitFor(() => expect(box()).toHaveFocus());
  act(() => page.getByRole("button", { name: "A note to someone you know" }).focus());
  const calendar = within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
    name: "Calendar",
  });
  const gone = AREAS.flatMap((area) => area.starters).find(
    (s) => s.title === "A note to someone you know",
  )?.skill;
  // One task: the rail key takes focus and opens Calendar, the start stops being listed, back.
  act(() => calendar.focus());
  fireEvent.click(calendar);
  engine.skills.entries = engine.skills.entries.filter((entry) => entry.name !== gone);
  act(() => queries.removeQueries({ queryKey: ["skills"] }));
  expect(document.activeElement).toBe(calendar);
  send("back");
  const again = within(await screen.findByRole("region", { name: "Sales" }));
  await again.findByRole("button", { name: "People to sell to" });
  await act(() => new Promise<void>((done) => setTimeout(done, 2600)));
  expect(document.activeElement).toBe(box());
});
