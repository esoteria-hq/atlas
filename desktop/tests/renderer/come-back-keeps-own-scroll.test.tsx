// A page that scrolls main itself as it comes back keeps that scroll when its height changes after.
import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FIND_MS } from "../../src/renderer/app/shell/keep-place";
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

const SEEN = 495;
const LONG = 2000;
const LEFT_AT = 300;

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
    grow: () =>
      act(() => {
        height += 400;
        main.append(document.createElement("div"));
      }),
  };
}

const lookEnds = () => act(() => vi.advanceTimersByTimeAsync(FIND_MS));

afterEach(() => vi.restoreAllMocks());

describe("a page that sets its own scroll as it comes back (R3)", () => {
  it("Settings left scrolled, a rail key away, Back: its height growing after leaves it at its own scroll", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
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
    await lookEnds();
    const own = page.scroll();
    expect(own).toBe(0);
    page.grow();
    await lookEnds();
    expect(page.scroll()).toBe(own);
  });
});
