// Note five as Fable ruled it (DESIGN-ROUND-START-TILES 10.8, NORTH-STAR A-KEYS-11 and A-KEYS-12):
// a come-back made with a key (Escape up a crumb; Command-[ and Command-], the menu's Back and
// Forward, a menu-bar pick included) puts focus on the row that was left, lit: the window turns
// keyboard-led in the same step that gives the row focus. A come-back with no key (a swipe, the top
// bar's Back pressed by pointer) in a window the keyboard did not lead gives the row back as its
// list's stop, with focus on the list. Led by the keyboard already, any come-back gives the row.
import { QueryClient } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { SWIPE_GAP_MS } from "../../src/renderer/app/shell/swipe";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openCard, openMainWindow, railTo, rowOf } from "./open-main-window";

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

const PEOPLE = [
  ["people/ana-lima.md", "Ana Lima"],
  ["people/ben-cole.md", "Ben Cole"],
  ["people/cleo-diaz.md", "Cleo Diaz"],
] as const;

function rolodexEngine() {
  const engine = new FakeEngine();
  for (const [path, name] of PEOPLE)
    engine.rolodexPages.add(
      pageOf(entryOf({ path, name, tab: "clients", relationship: "client" })),
    );
  return engine;
}

const root = () => document.documentElement;
const keyboardLed = () => root().dataset.keyboard !== undefined;
const cleo = () => screen.getByRole("button", { name: /Cleo Diaz/ });
const rail = () => screen.getByRole("navigation", { name: "Atlas" });

/** The window led by the keyboard (a walking key) or by the pointer (a press), as he comes back. */
function lead(by: "keyboard" | "pointer") {
  if (by === "keyboard") fireEvent.keyDown(document.body, { key: "Tab" });
  else fireEvent.pointerDown(document.body);
}

/** Rolodex, focus left on Cleo, then Cleo's own page opened from that row. */
async function onCleosPage(engine = rolodexEngine()) {
  const { send, menu } = fakeMenu();
  const clients = vi.spyOn(QueryClient.prototype, "mount");
  const { user } = await openMainWindow({ engine, bridge: { menu } });
  const queries = clients.mock.contexts.at(-1) as QueryClient;
  clients.mockRestore();
  await railTo(user, "Rolodex");
  const row = await screen.findByRole("button", { name: /Cleo Diaz/ });
  act(() => row.focus());
  await user.keyboard("{Enter}");
  await screen.findByRole("heading", { level: 1, name: "Cleo Diaz" });
  // The Rolodex's kept read, let go: coming back reads its pages again.
  const forget = () => act(() => queries.removeQueries({ type: "inactive" }));
  return { user, send, engine, forget };
}

/** Rolodex, focus left on Cleo, then Calendar from the rail. */
async function onCalendarFromRolodex() {
  const { send, menu } = fakeMenu();
  const { user } = await openMainWindow({ engine: rolodexEngine(), bridge: { menu } });
  await railTo(user, "Rolodex");
  const row = await screen.findByRole("button", { name: /Cleo Diaz/ });
  act(() => row.focus());
  await railTo(user, "Calendar");
  await waitFor(() =>
    expect(screen.queryByRole("heading", { level: 1, name: "Rolodex" })).toBeNull(),
  );
  return { user, send };
}

async function swipeBack() {
  act(() => {
    for (let i = 0; i < 4; i++) fireEvent.wheel(window, { deltaX: -60, deltaY: 0 });
  });
  await new Promise((resolve) => setTimeout(resolve, SWIPE_GAP_MS + 10));
}

/** Back on Rolodex, its rows drawn and the arrival's frames run. */
async function backOnRolodex() {
  await screen.findByRole("heading", { level: 1, name: "Rolodex" });
  await screen.findByRole("button", { name: /Cleo Diaz/ });
  await act(() => new Promise<void>((done) => setTimeout(done, 100)));
}

/** What the come-back gave: the row lit, or the row as its list's stop with focus on the list. */
function given() {
  const active = document.activeElement;
  return {
    onRow: active === cleo(),
    onList: !!active && active !== cleo() && active.contains(cleo()),
    stop: cleo().getAttribute("tabindex"),
    keyboardLed: keyboardLed(),
  };
}
const LIT = { onRow: true, onList: false, stop: "0", keyboardLed: true };
const ON_LIST = { onRow: false, onList: true, stop: "0", keyboardLed: false };

afterEach(() => {
  delete root().dataset.keyboard;
});

describe.each(["keyboard", "pointer"] as const)("a window led by the %s", (by) => {
  it("Escape up the crumb gives back the row left, lit", async () => {
    const { user } = await onCleosPage();
    lead(by);
    await user.keyboard("{Escape}");
    await backOnRolodex();
    expect(given()).toEqual(LIT);
  });

  it("Command-[ (the menu's Back) gives back the row left, lit", async () => {
    const { send } = await onCleosPage();
    lead(by);
    send("back");
    await backOnRolodex();
    expect(given()).toEqual(LIT);
  });

  it("Command-] (the menu's Forward) gives back the row left, lit", async () => {
    const { send } = await onCalendarFromRolodex();
    send("back");
    await backOnRolodex();
    send("back");
    await waitFor(() =>
      expect(screen.queryByRole("heading", { level: 1, name: "Rolodex" })).toBeNull(),
    );
    lead(by);
    send("forward");
    await backOnRolodex();
    expect(given()).toEqual(LIT);
  });

  it("a swipe gives back the row left: lit when the keyboard led, else the list's stop", async () => {
    await onCalendarFromRolodex();
    lead(by);
    await swipeBack();
    await backOnRolodex();
    expect(given()).toEqual(by === "keyboard" ? LIT : ON_LIST);
  });

  it("the top bar's Back gives back the row left: lit when the keyboard led, else the list's stop", async () => {
    await onCleosPage();
    lead(by);
    const back = screen.getByRole("button", { name: "Back" });
    if (by === "pointer") fireEvent.pointerDown(back);
    fireEvent.click(back);
    await backOnRolodex();
    expect(given()).toEqual(by === "keyboard" ? LIT : ON_LIST);
  });
});

it("the swipe and the menu's Back share one move, and only the menu's counts as a key", async () => {
  const { send, user } = await onCalendarFromRolodex();
  lead("pointer");
  await swipeBack();
  await backOnRolodex();
  expect(given()).toEqual(ON_LIST);
  // Out again from the same row, and back the other way: the menu's Back.
  act(() => cleo().focus());
  await railTo(user, "Calendar");
  await waitFor(() =>
    expect(screen.queryByRole("heading", { level: 1, name: "Rolodex" })).toBeNull(),
  );
  lead("pointer");
  send("back");
  await backOnRolodex();
  expect(given()).toEqual(LIT);
});

it("the window turns keyboard-led in the same step as the row takes focus, read at the focus event", async () => {
  const { user } = await onCleosPage();
  lead("pointer");
  const at: (string | undefined)[] = [];
  const heard = (event: FocusEvent) => {
    const row = event.target instanceof Element ? event.target : null;
    if (row?.matches("[data-roving]") && /Cleo Diaz/.test(row.textContent ?? ""))
      at.push(root().dataset.keyboard);
  };
  document.addEventListener("focusin", heard);
  await user.keyboard("{Escape}");
  await backOnRolodex();
  document.removeEventListener("focusin", heard);
  expect(at).not.toHaveLength(0);
  expect(at.every((flag) => flag === "")).toBe(true);
});

/** Cleo's page, with the Rolodex's next read held: the rows come back late. */
async function heldRolodex(engine: FakeEngine) {
  const answers: (() => void)[] = [];
  const list = engine.handlers["rolodex.pages"];
  engine.handlers["rolodex.pages"] = (params, exchange) =>
    void answers.push(() => list(params, exchange));
  return {
    release: () =>
      act(() => {
        for (const answer of answers.splice(0)) answer();
      }),
  };
}

it("a pointer press between the key and a late row makes it a pointer come-back", async () => {
  const engine = rolodexEngine();
  const { user, forget } = await onCleosPage(engine);
  const held = await heldRolodex(engine);
  forget();
  lead("pointer");
  await user.keyboard("{Escape}");
  await screen.findByRole("heading", { level: 1, name: "Rolodex" });
  fireEvent.pointerDown(document.body);
  held.release();
  await backOnRolodex();
  expect(given()).toEqual(ON_LIST);
});

describe.each(["keyboard", "pointer"] as const)(
  "the flag is left as it was, in a window led by the %s",
  (by) => {
    it("when the row left is never found", async () => {
      const engine = rolodexEngine();
      const { user, forget } = await onCleosPage(engine);
      engine.rolodexPages.pages.delete("people/cleo-diaz.md");
      forget();
      lead(by);
      await user.keyboard("{Escape}");
      await screen.findByRole("heading", { level: 1, name: "Rolodex" });
      await act(() => new Promise<void>((done) => setTimeout(done, 2200)));
      expect(keyboardLed()).toBe(by === "keyboard");
    });

    it("when focus is no longer free", async () => {
      const engine = rolodexEngine();
      const { user, forget } = await onCleosPage(engine);
      const held = await heldRolodex(engine);
      forget();
      lead(by);
      await user.keyboard("{Escape}");
      await screen.findByRole("heading", { level: 1, name: "Rolodex" });
      const calendar = within(rail()).getByRole("button", { name: "Calendar" });
      act(() => calendar.focus());
      held.release();
      await backOnRolodex();
      expect(document.activeElement).toBe(calendar);
      expect(keyboardLed()).toBe(by === "keyboard");
    });
  },
);

const EMAIL_CARD: ApprovalCard = {
  id: "card-email",
  session_id: "session-7",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@globex.com: Pricing for Q4",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
    thread_id: "t-pricing",
  },
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: Date.now() / 1000,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

// Escape closing a card is not a come-back (10.8 (d), C.5): its row takes focus back, and the window
// stays as the pointer left it. Passes before and after.
it("Escape closing a card opened by pointer puts focus on its row and leaves the window pointer-led", async () => {
  const engine = new FakeEngine();
  const other: ApprovalCard = {
    ...EMAIL_CARD,
    id: "card-other",
    summary: "Email to dana@acme.com: Thursday agenda",
    proposed_at: EMAIL_CARD.proposed_at - 600,
  };
  for (const each of [EMAIL_CARD, other]) engine.cards.set(each.id, structuredClone(each));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  await openCard(user, other.summary);
  expect(keyboardLed()).toBe(false);
  await user.keyboard("{Escape}");
  const row = await screen.findByRole("button", { name: rowOf(other.summary) });
  await waitFor(() => expect(document.activeElement).toBe(row));
  expect(keyboardLed()).toBe(false);
});
