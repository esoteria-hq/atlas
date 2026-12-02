// Coming back to Calendar from a meeting opened by pointer (Rule C.6, D-b5; DESIGN-ROUND-START-TILES
// 10.8): Command-[ (the menu's Back) is a come-back made with a key, so the meeting left takes focus,
// lit, in view, as Escape up the meeting's crumb already gives it. A come-back with no key (a swipe)
// in a window the pointer led lights nothing: a meeting has no list of its own, so focus rests on
// main (10.6 line 2, note five).
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { SWIPE_GAP_MS } from "../../src/renderer/app/shell/swipe";
import { ROW_CLEAR_PX } from "../../src/renderer/lib/scroll-into-view";
import { openMainWindow, railTo } from "./open-main-window";
import { heading, NOW, rolodex, sources } from "./meeting-world";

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

const root = () => document.documentElement;
const day = () => within(screen.getByRole("complementary", { name: "The day" }));
const globex = () => day().getByRole("button", { name: /Globex renewal call/ });

/** The pane main shows, and where the meeting's key sits in main's content: below the pane's foot
 * at scroll 0, so only a move brings it into view. */
const SEEN = 552;
const AT = 600;
const ROW = 40;
const box = (top: number, height: number) =>
  ({ top, bottom: top + height, height, left: 0, right: 800, width: 800, x: 0, y: top }) as DOMRect;

/** Lays main out with a scroll place of its own, and the meeting's key (drawn later, as the page
 * comes back) where that place puts it. */
function layOut() {
  const main = screen.getByRole("main");
  let scroll = 0;
  Object.defineProperty(main, "scrollTop", {
    configurable: true,
    get: () => scroll,
    set: (top: number) => {
      scroll = top;
    },
  });
  main.getBoundingClientRect = () => box(0, SEEN);
  const drawn = HTMLElement.prototype.getBoundingClientRect;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (this.matches(".meeting-head") && this.textContent?.includes("Globex renewal call"))
      return box(AT - scroll, ROW);
    return drawn.call(this);
  });
  return { scroll: () => scroll };
}

/** Calendar, then today's open meeting opened by a pointer press on "Open the meeting". */
async function onGlobexByPointer() {
  const { send, menu } = fakeMenu();
  const { user } = await openMainWindow({
    engine: rolodex(),
    sources: sources(),
    bridge: { menu },
  });
  await railTo(user, "Calendar");
  const open = await day().findByRole("button", { name: /Open the meeting/ });
  fireEvent.pointerDown(open);
  await user.click(open);
  await heading("Globex renewal call");
  return { user, send };
}

/** Back on Calendar with the day's meetings drawn. */
async function backOnCalendar() {
  await waitFor(() =>
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/October 2026/),
  );
  await day().findByRole("button", { name: /Globex renewal call/ });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  delete root().dataset.keyboard;
});

describe("coming back to Calendar from a meeting opened by pointer", () => {
  it("Command-[ gives focus to the meeting left, lit and in view", async () => {
    const { send } = await onGlobexByPointer();
    expect(root().dataset.keyboard).toBeUndefined();
    const page = layOut();
    send("back");
    await backOnCalendar();
    await waitFor(() => expect(document.activeElement).toBe(globex()));
    expect(root().dataset.keyboard).toBeDefined();
    // In view: the key's box sits whole in the pane, clear of its foot.
    const top = AT - page.scroll();
    expect(top).toBeGreaterThanOrEqual(0);
    expect(top + ROW + ROW_CLEAR_PX).toBeLessThanOrEqual(SEEN + 0.5);
  });

  it("Escape up the crumb gives focus to the meeting left, lit", async () => {
    const { user } = await onGlobexByPointer();
    await user.keyboard("{Escape}");
    await backOnCalendar();
    await waitFor(() => expect(document.activeElement).toBe(globex()));
    expect(root().dataset.keyboard).toBeDefined();
  });

  it("a swipe back lights nothing: focus rests on main, the window still led by the pointer", async () => {
    await onGlobexByPointer();
    act(() => {
      for (let i = 0; i < 4; i++) fireEvent.wheel(window, { deltaX: -60, deltaY: 0 });
    });
    await act(() => new Promise<void>((done) => setTimeout(done, SWIPE_GAP_MS + 10)));
    await backOnCalendar();
    await act(() => new Promise<void>((done) => setTimeout(done, 100)));
    expect(document.activeElement).toBe(screen.getByRole("main"));
    expect(root().dataset.keyboard).toBeUndefined();
  });

  it("Command-] forward to a Calendar visit left from nothing lights nothing: focus rests on main", async () => {
    // The meeting's page is the one just left, but this Calendar visit was not left from it.
    const { user, send } = await onGlobexByPointer();
    await railTo(user, "Calendar");
    await backOnCalendar();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
    send("back");
    await heading("Globex renewal call");
    send("forward");
    await backOnCalendar();
    await act(() => new Promise<void>((done) => setTimeout(done, 100)));
    expect(document.activeElement).toBe(screen.getByRole("main"));
    expect(root().dataset.keyboard).toBeUndefined();
  });

  it("Command-] forward to a Calendar visit left from nothing, in a window the keyboard leads, lights nothing: focus rests on main, the window still keyboard-led", async () => {
    // The same walk, led by the keyboard: Tab on this Calendar visit, then no pointer press.
    const { user, send } = await onGlobexByPointer();
    await railTo(user, "Calendar");
    await backOnCalendar();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("main")));
    await user.keyboard("{Tab}");
    expect(root().dataset.keyboard).toBeDefined();
    send("back");
    await heading("Globex renewal call");
    expect(root().dataset.keyboard).toBeDefined();
    send("forward");
    await backOnCalendar();
    expect(globex()).toBeInTheDocument();
    await act(() => new Promise<void>((done) => setTimeout(done, 100)));
    expect(document.activeElement).toBe(screen.getByRole("main"));
    expect(document.activeElement).not.toBe(globex());
    expect(root().dataset.keyboard).toBeDefined();
  });
});
