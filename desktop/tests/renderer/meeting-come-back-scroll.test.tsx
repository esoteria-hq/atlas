// The Calendar's come-back from a meeting, in the whole window (FABLE-CRITERIA item 3, S-3 and
// S-5; A-KEYS-39): at 840x560 picking a day leaves Calendar at 82; the meeting opened from there
// starts at its top, and Command-[ or Escape up its crumb gives Calendar back at 82, the meeting's
// head whole, whether the meeting was opened for the first time or after another walk. Before,
// the meeting arrived at Calendar's 82 cut to its own height (7), and Calendar came back at that.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { openMainWindow, railTo } from "./open-main-window";
import { heading, NOW, rolodex, sources } from "./meeting-world";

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

/** main's pane at 840x560, the Calendar's and the meeting's heights, and where the meeting's head
 * sits in the Calendar's content. */
const SEEN = 495;
const CALENDAR = 577;
const MEETING = 502;
const LEFT_AT = CALENDAR - SEEN;
const HEAD_AT = 300;
const HEAD = 40;
const box = (top: number, height: number) =>
  ({ top, bottom: top + height, height, left: 0, right: 800, width: 800, x: 0, y: top }) as DOMRect;

const day = () => within(screen.getByRole("complementary", { name: "The day" }));
const globex = () => day().getByRole("button", { name: /Globex renewal call/ });

/** Lays main out as a browser does: its scroll is cut to the page drawn (Calendar or the meeting),
 * and the meeting's head on the Calendar stands where the scroll puts it. */
function layOut() {
  const main = screen.getByRole("main");
  let scroll = 0;
  const height = () =>
    /October 2026/.test(main.querySelector("h1")?.textContent ?? "") ? CALENDAR : MEETING;
  const cut = () => (scroll = Math.max(0, Math.min(scroll, height() - SEEN)));
  Object.defineProperties(main, {
    scrollTop: {
      configurable: true,
      get: cut,
      set: (top: number) => {
        scroll = top;
        cut();
      },
    },
    scrollHeight: { configurable: true, get: height },
    clientHeight: { configurable: true, get: () => SEEN },
  });
  main.getBoundingClientRect = () => box(0, SEEN);
  const drawn = HTMLElement.prototype.getBoundingClientRect;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (this.matches(".meeting-head") && this.textContent?.includes("Globex renewal call"))
      return box(HEAD_AT - cut(), HEAD);
    return drawn.call(this);
  });
  return { main, scroll: cut };
}

async function onCalendar() {
  const { send, menu } = fakeMenu();
  const { user } = await openMainWindow({
    engine: rolodex(),
    sources: sources(),
    bridge: { menu },
  });
  await railTo(user, "Calendar");
  await day().findByRole("button", { name: /Open the meeting/ });
  return { user, send, page: layOut() };
}

/** Calendar left at 82, the meeting opened by pointer: its scroll as it arrives. */
async function openTheMeeting(
  user: Awaited<ReturnType<typeof onCalendar>>["user"],
  page: ReturnType<typeof layOut>,
) {
  page.main.scrollTop = LEFT_AT;
  const open = day().getByRole("button", { name: /Open the meeting/ });
  fireEvent.pointerDown(open);
  await user.click(open);
  await heading("Globex renewal call");
  return page.scroll();
}

async function backOnCalendar() {
  await waitFor(() =>
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/October 2026/),
  );
  await waitFor(() => expect(document.activeElement).toBe(globex()));
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  delete document.documentElement.dataset.keyboard;
});

describe("Calendar left at 82 for a meeting, and come back to", () => {
  it.each(["Command-[", "Escape"] as const)(
    "%s, first and after another walk: the meeting starts at its top, Calendar comes back at 82 with the head whole",
    async (how) => {
      const { user, send, page } = await onCalendar();
      const seen: { meeting: number; calendar: number }[] = [];
      for (let walk = 0; walk < 2; walk++) {
        const meeting = await openTheMeeting(user, page);
        if (how === "Command-[") send("back");
        else await user.keyboard("{Escape}");
        await backOnCalendar();
        seen.push({ meeting, calendar: page.scroll() });
      }
      expect(seen).toEqual([
        { meeting: 0, calendar: LEFT_AT },
        { meeting: 0, calendar: LEFT_AT },
      ]);
      const head = globex().getBoundingClientRect();
      expect(head.top).toBeGreaterThanOrEqual(0);
      expect(head.bottom).toBeLessThanOrEqual(SEEN);
    },
  );
});
