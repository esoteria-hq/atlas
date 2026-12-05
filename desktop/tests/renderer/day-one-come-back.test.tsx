// On a come-back, an area page on its day one puts focus on the start that was left, not in the
// box.
import { QueryClient } from "@tanstack/react-query";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { act } from "react";
import { expect, it, vi } from "vitest";
import { FIND_MS } from "../../src/renderer/app/shell/keep-place";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { AREAS } from "../../src/renderer/app/work/areas";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

const ARRIVED_MS = 40;
const later = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

const box = () => screen.getByRole("main").querySelector<HTMLTextAreaElement>("[data-area-box]");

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

async function backWithTheStartLeftGone(moveFirst: boolean) {
  vi.useFakeTimers({ shouldAdvanceTime: true });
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
  const starts = () =>
    within(screen.getByRole("region", { name: "Sales" }))
      .getAllByRole("button")
      .filter((key) => key.matches("[data-roving]"));
  const left = page.getByRole("button", { name: "A note to someone you know" });
  const at = starts().indexOf(left);
  act(() => left.focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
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
  for (const ms of [ARRIVED_MS, FIND_MS]) {
    await later(ms);
    expect(document.activeElement).not.toBe(atOldPlace);
    expect(document.activeElement).toBe(box());
  }
  expect(document.documentElement.dataset.keyboard).toBe(flagBefore);
});

it("the same come-back with focus moved to the rail meanwhile: nothing moves", async () => {
  const { rail } = await backWithTheStartLeftGone(true);
  await later(ARRIVED_MS + FIND_MS);
  expect(document.activeElement).toBe(rail);
});

it("back pressed before Calendar arrived, focus still on the rail key that opened it: the box takes focus (exception 9)", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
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
  act(() => calendar.focus());
  fireEvent.click(calendar);
  engine.skills.entries = engine.skills.entries.filter((entry) => entry.name !== gone);
  act(() => queries.removeQueries({ queryKey: ["skills"] }));
  expect(document.activeElement).toBe(calendar);
  send("back");
  const again = within(await screen.findByRole("region", { name: "Sales" }));
  await again.findByRole("button", { name: "People to sell to" });
  await later(ARRIVED_MS + FIND_MS);
  expect(document.activeElement).toBe(box());
});
