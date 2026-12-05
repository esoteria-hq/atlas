// An area page's day-one focus in the box takes focus only where keep-place says focus is free.
import { QueryClient } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it, onTestFinished, vi } from "vitest";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { AREAS } from "../../src/renderer/app/work/areas";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { must } from "./board-fixtures";
import { openMainWindow, railTo } from "./open-main-window";
import { sessionLog } from "./open-session";

function dayOne() {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  // The fake engine's own identifier for the user. allow-word: rep
  engine.rep.mailbox = { provider: "google", address: "jordan@acme.com" } as never; // allow-word: rep
  engine.seed(
    "acme",
    [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ],
    "Acme",
  );
  return engine;
}

function hold(engine: FakeEngine, method: "approval.list" | "trail.list") {
  const answers: (() => void)[] = [];
  const handlers = engine.handlers as unknown as Record<string, (p: unknown, e: unknown) => void>;
  const answer = handlers[method];
  if (!answer) throw new Error(method);
  handlers[method] = (params, exchange) => void answers.push(() => answer(params, exchange));
  return {
    asked: () => answers.length,
    release: () =>
      act(() => {
        for (const one of answers.splice(0)) one();
      }),
  };
}

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

const box = () => screen.getByRole("main").querySelector<HTMLTextAreaElement>("[data-area-box]");
const railRow = (name: string) =>
  within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", { name });

async function returnOpensAcmeAndStartsNothing(
  engine: FakeEngine,
  user: Awaited<ReturnType<typeof openMainWindow>>["user"],
) {
  const chats = engine.stored.listed().length;
  const sent = engine.calls.filter((call) => call === "prompt.submit").length;
  await user.keyboard("{Enter}");
  expect(await within(sessionLog()).findByText("Acme renews in March.")).toBeVisible();
  expect(engine.stored.listed()).toHaveLength(chats);
  expect(engine.calls.filter((call) => call === "prompt.submit")).toHaveLength(sent);
}

async function salesArrived(user: Awaited<ReturnType<typeof openMainWindow>>["user"]) {
  await railTo(user, "Sales");
  await screen.findByRole("region", { name: "Sales" });
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
}

it("T2: on day one opened from the rail, a late read leaves focus on a rail chat row, and Return opens that chat", async () => {
  const engine = dayOne();
  const trail = hold(engine, "trail.list");
  const { user } = await openMainWindow({ engine });
  await salesArrived(user);
  const row = railRow("Acme");
  act(() => row.focus());
  await waitFor(() => expect(trail.asked()).toBeGreaterThan(0));
  trail.release();
  await waitFor(() => expect(box()).not.toBeNull());
  await frame();
  await frame();
  expect(document.activeElement).toBe(row);
  await returnOpensAcmeAndStartsNothing(engine, user);
});

it("T6: on day one opened from the rail, needs read late leave focus on a rail chat row, and Return opens that chat", async () => {
  const engine = dayOne();
  const needs = hold(engine, "approval.list");
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Sales");
  await screen.findByRole("heading", { level: 1, name: "Sales" });
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
  const row = railRow("Acme");
  act(() => row.focus());
  await waitFor(() => expect(needs.asked()).toBeGreaterThan(0));
  needs.release();
  await screen.findByRole("button", { name: "People to sell to" });
  await frame();
  await frame();
  expect(document.activeElement).toBe(row);
  await returnOpensAcmeAndStartsNothing(engine, user);
});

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

it("T5: coming back to day one having left a start, touching nothing, puts focus on that start, not in the box", async () => {
  const engine = dayOne();
  const { send, menu } = fakeMenu();
  const { user } = await openMainWindow({ engine, bridge: { menu } });
  await railTo(user, "Sales");
  const start = await within(await screen.findByRole("region", { name: "Sales" })).findByRole(
    "button",
    { name: "A note to someone you know" },
  );
  await waitFor(() => expect(document.activeElement).toBe(box()));
  act(() => start.focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  send("back");
  await screen.findByRole("region", { name: "Sales" });
  const again = await screen.findByRole("button", { name: "A note to someone you know" });
  await frame();
  await frame();
  await waitFor(() => expect(document.activeElement).toBe(again));
  await new Promise((done) => setTimeout(done, 100));
  expect(document.activeElement).toBe(again);
  expect(document.activeElement).not.toBe(box());
});

it("on day one opened from the rail with nothing touched, the box takes focus as before", async () => {
  const engine = dayOne();
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Sales");
  await screen.findByRole("region", { name: "Sales" });
  await waitFor(() => expect(document.activeElement).toBe(box()));
});

it("coming back to day one with no start left takes the box as before", async () => {
  const engine = dayOne();
  const { send, menu } = fakeMenu();
  const { user } = await openMainWindow({ engine, bridge: { menu } });
  await railTo(user, "Sales");
  await screen.findByRole("region", { name: "Sales" });
  await waitFor(() => expect(document.activeElement).toBe(box()));
  act(() => screen.getByRole("main").focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  send("back");
  await screen.findByRole("region", { name: "Sales" });
  await waitFor(() => expect(document.activeElement).toBe(box()));
});

async function openWithQueries(engine: FakeEngine, menu: ReturnType<typeof fakeMenu>["menu"]) {
  const clients = vi.spyOn(QueryClient.prototype, "mount");
  const opened = await openMainWindow({ engine, bridge: { menu } });
  const queries = clients.mock.contexts.at(-1) as QueryClient;
  clients.mockRestore();
  return { ...opened, queries };
}

async function leaveAStartThatGoes(
  pick: (starts: HTMLElement[]) => HTMLElement,
  { keyboardLed = false } = {},
) {
  const engine = dayOne();
  const { send, menu } = fakeMenu();
  const { user, queries } = await openWithQueries(engine, menu);
  await railTo(user, "Sales");
  const page = await screen.findByRole("region", { name: "Sales" });
  await within(page).findByRole("button", { name: "People to sell to" });
  await waitFor(() => expect(document.activeElement).toBe(box()));
  const starts = [...page.querySelectorAll<HTMLElement>("[data-starter-tile]")];
  const left = pick(starts);
  const title = left.getAttribute("data-starter-tile") ?? "";
  const rows = [...screen.getByRole("main").querySelectorAll<HTMLElement>("[data-roving]")];
  const at = rows.indexOf(left);
  act(() => left.focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  const skill = AREAS.flatMap((a) => a.starters).find((s) => s.title === title)?.skill;
  engine.skills.entries = engine.skills.entries.filter((s) => s.name !== skill);
  act(() => queries.removeQueries({ queryKey: ["skills"] }));
  if (keyboardLed) document.documentElement.dataset.keyboard = "";
  const focused: Element[] = [];
  const took = (event: FocusEvent) => void focused.push(event.target as Element);
  document.addEventListener("focusin", took);
  onTestFinished(() => document.removeEventListener("focusin", took));
  send("back");
  await screen.findByRole("region", { name: "Sales" });
  await screen.findByRole("button", { name: "People to sell to" });
  expect(screen.queryByRole("button", { name: title })).toBeNull();
  return { at, title, focused };
}

const rowsNow = () => [...screen.getByRole("main").querySelectorAll<HTMLElement>("[data-roving]")];
const keyboardFlag = () => document.documentElement.dataset.keyboard !== undefined;

it("the start left is gone and another sits at its place: the box has focus at once and keeps it, and that start never has it", async () => {
  const { at, focused } = await leaveAStartThatGoes((starts) => must(starts[4]));
  await waitFor(() => expect(document.activeElement).toBe(box()), { timeout: 500 });
  const there = rowsNow()[at];
  expect(there).toHaveAttribute("data-starter-tile");
  await act(() => new Promise((done) => setTimeout(done, 2600)));
  expect(document.activeElement).toBe(box());
  expect(focused).not.toContain(there);
}, 10_000);

it("the start left is gone and no row sits at its place: the box has focus at once, not after keep-place's 2 s watch", async () => {
  await leaveAStartThatGoes((starts) => must(starts.at(-1)));
  await waitFor(() => expect(document.activeElement).toBe(box()), { timeout: 500 });
}, 10_000);

it("the start left is gone, in a window not keyboard-led: the box takes focus and the keyboard flag stays off", async () => {
  await leaveAStartThatGoes((starts) => must(starts[4]));
  await waitFor(() => expect(document.activeElement).toBe(box()), { timeout: 500 });
  await act(() => new Promise((done) => setTimeout(done, 2600)));
  expect(keyboardFlag()).toBe(false);
}, 10_000);

it("the start left is gone, in a window already keyboard-led: the box takes focus and the keyboard flag stays on", async () => {
  await leaveAStartThatGoes((starts) => must(starts[4]), { keyboardLed: true });
  await waitFor(() => expect(document.activeElement).toBe(box()), { timeout: 500 });
  await act(() => new Promise((done) => setTimeout(done, 2600)));
  expect(keyboardFlag()).toBe(true);
}, 10_000);

function holdStarts(engine: FakeEngine) {
  const answers: (() => void)[] = [];
  const list = engine.handlers["skill.list"];
  engine.handlers["skill.list"] = (params, exchange) =>
    void answers.push(() => list(params, exchange));
  return {
    asked: () => answers.length,
    release: () =>
      act(() => {
        for (const answer of answers.splice(0)) answer();
      }),
  };
}

function focusTaken() {
  const took: Element[] = [];
  const seen = (event: FocusEvent) => void took.push(event.target as Element);
  document.addEventListener("focusin", seen);
  onTestFinished(() => document.removeEventListener("focusin", seen));
  return took;
}

async function pageDrawsAgain(engine: FakeEngine, queries: QueryClient) {
  const asked = () => engine.calls.filter((call) => call === "skill.list").length;
  const before = asked();
  engine.skills.entries = [...engine.skills.entries, engineSkill("a-skill-of-no-area")];
  await act(() => queries.invalidateQueries({ queryKey: ["skills"] }));
  await waitFor(() => expect(asked()).toBeGreaterThan(before));
}

it("coming back to day one, the start left takes focus back; later, with focus on the page and the page drawn again, the box never takes it", async () => {
  const engine = dayOne();
  const { send, menu } = fakeMenu();
  const { user, queries } = await openWithQueries(engine, menu);
  await railTo(user, "Sales");
  const start = await within(await screen.findByRole("region", { name: "Sales" })).findByRole(
    "button",
    { name: "A note to someone you know" },
  );
  await waitFor(() => expect(document.activeElement).toBe(box()));
  act(() => start.focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  send("back");
  const again = await screen.findByRole("button", { name: "A note to someone you know" });
  await waitFor(() => expect(document.activeElement).toBe(again));
  const main = screen.getByRole("main");
  act(() => main.focus());
  const took = focusTaken();
  await pageDrawsAgain(engine, queries);
  await frame();
  await frame();
  expect(took).not.toContain(box());
  expect(document.activeElement).toBe(main);
});

it("on day one, focus moved to the rail as the page's reads land keeps the box from taking it later, with focus on the page and the page drawn again", async () => {
  const engine = dayOne();
  const trail = hold(engine, "trail.list");
  const { user, queries } = await openWithQueries(engine, fakeMenu().menu);
  await salesArrived(user);
  act(() => railRow("Acme").focus());
  await waitFor(() => expect(trail.asked()).toBeGreaterThan(0));
  trail.release();
  await waitFor(() => expect(box()).not.toBeNull());
  await frame();
  expect(document.activeElement).toBe(railRow("Acme"));
  const main = screen.getByRole("main");
  act(() => main.focus());
  const took = focusTaken();
  await pageDrawsAgain(engine, queries);
  await frame();
  await frame();
  expect(took).not.toContain(box());
  expect(document.activeElement).toBe(main);
});

it("coming back to day one while its starts draw late, focus moved to a rail chat row: the box never takes it, and Return opens that chat", async () => {
  const engine = dayOne();
  const { send, menu } = fakeMenu();
  const { user, queries } = await openWithQueries(engine, menu);
  await railTo(user, "Sales");
  const page = within(await screen.findByRole("region", { name: "Sales" }));
  const start = await page.findByRole("button", { name: "A note to someone you know" });
  await waitFor(() => expect(document.activeElement).toBe(box()));
  act(() => start.focus());
  await railTo(user, "Calendar");
  await waitFor(() => expect(screen.queryByRole("region", { name: "Sales" })).toBeNull());
  const starts = holdStarts(engine);
  act(() => queries.removeQueries({ queryKey: ["skills"] }));
  send("back");
  await screen.findByRole("region", { name: "Sales" });
  expect(screen.queryByRole("button", { name: "A note to someone you know" })).toBeNull();
  const row = railRow("Acme");
  act(() => row.focus());
  const took = focusTaken();
  await waitFor(() => expect(starts.asked()).toBeGreaterThan(0));
  starts.release();
  await screen.findByRole("button", { name: "A note to someone you know" });
  await frame();
  await frame();
  expect(took).not.toContain(box());
  expect(document.activeElement).toBe(row);
  await returnOpensAcmeAndStartsNothing(engine, user);
  expect(engine.calls.filter((call) => call === "prompt.submit")).toHaveLength(0);
});

it("on day one opened from the rail, needs read late leave focus in the rail's open menu, and the box never takes it", async () => {
  const engine = dayOne();
  const needs = hold(engine, "approval.list");
  const { user } = await openMainWindow({ engine });
  await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  await railTo(user, "Sales");
  await screen.findByRole("heading", { level: 1, name: "Sales" });
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
  expect(document.activeElement).not.toBe(box());
  const sent = engine.calls.filter((call) => call === "prompt.submit").length;
  act(() => screen.getByRole("button", { name: /^Chats/ }).focus());
  await user.keyboard("{ArrowRight}");
  const chats = await screen.findByRole("menu", { name: "Chats" });
  await user.keyboard("{ArrowDown}{ArrowDown}");
  const item = within(chats).getByRole("menuitem", { name: "Acme" });
  expect(item).toHaveFocus();
  const left: Element[] = [];
  const outside = (event: FocusEvent) => {
    if (event.target instanceof Element && !chats.contains(event.target)) left.push(event.target);
  };
  document.addEventListener("focusin", outside);
  onTestFinished(() => document.removeEventListener("focusin", outside));
  await waitFor(() => expect(needs.asked()).toBeGreaterThan(0));
  needs.release();
  await screen.findByRole("button", { name: "People to sell to", hidden: true });
  await frame();
  await frame();
  expect(left).toEqual([]);
  expect(item).toHaveFocus();
  await returnOpensAcmeAndStartsNothing(engine, user);
  expect(engine.calls.filter((call) => call === "prompt.submit")).toHaveLength(sent);
});
