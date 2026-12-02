// A page that scrolls main itself as it comes back keeps that scroll when its height changes
// after (FABLE-CRITERIA item 3, R3), in the whole window, so Shell's real order holds: the
// starting scroll's layout effect ahead of the page's own. Settings puts a section shown at its
// top. Before, a come-back to Settings left scrolled down armed the watch for a page still drawing
// (the pane short of the scroll it was left at), and the next height change in main put the pane
// back at that scroll, over Settings' own.
import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { openMainWindow, railTo } from "./open-main-window";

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

/** main's pane at 840x560, and a long page's height. */
const SEEN = 495;
const LONG = 2000;
const LEFT_AT = 300;

/** Lays main out as a browser does: its scroll cut to the page's height, which the test grows. */
function layOut() {
  const main = screen.getByRole("main");
  let scroll = 0;
  let height = LONG;
  const cut = () => (scroll = Math.max(0, Math.min(scroll, height - SEEN)));
  const set = (top: number) => {
    scroll = top;
    cut();
  };
  Object.defineProperties(main, {
    scrollTop: { configurable: true, get: cut, set },
    scrollHeight: { configurable: true, get: () => height },
    clientHeight: { configurable: true, get: () => SEEN },
  });
  main.scrollTo = ((options: ScrollToOptions) =>
    set(options.top ?? scroll)) as typeof main.scrollTo;
  return {
    main,
    scroll: cut,
    /** The page grows, as data landing in it does. */
    grow: () =>
      act(() => {
        height += 400;
        main.append(document.createElement("div"));
      }),
  };
}

/** Lets a few of the window's frames run. */
const frames = () => act(() => new Promise((resolve) => setTimeout(resolve, 100)));

afterEach(() => vi.restoreAllMocks());

describe("a page that sets its own scroll as it comes back (R3)", () => {
  it("Settings left scrolled, a rail key away, Back: its height growing after leaves it at its own scroll", async () => {
    const { send, menu } = fakeMenu();
    const { user } = await openMainWindow({ bridge: { menu } });
    await railTo(user, "Settings");
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    const page = layOut();
    page.main.scrollTop = LEFT_AT;
    await railTo(user, "Home");
    await waitFor(() =>
      expect(screen.getByRole("heading", { level: 1 })).not.toHaveTextContent("Settings"),
    );
    send("back");
    await screen.findByRole("heading", { level: 1, name: "Settings" });
    await frames();
    const own = page.scroll();
    expect(own).toBe(0);
    page.grow();
    await frames();
    expect(page.scroll()).toBe(own);
  });
});
