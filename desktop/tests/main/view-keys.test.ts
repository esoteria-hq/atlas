// Keys inside a view's sealed frame (FIX-SPEC-R6 S31): main passes the first Escape and Cmd+Return
// to the view, keeps the second Escape and brings focus out, and hands Cmd+K to the window.
import type { Input } from "electron";
import { describe, expect, it, vi } from "vitest";
import { SealedPages } from "../../src/main/sealed-pages";
import { ESCAPE_TWICE_MS, isViewFrame, viewKeys } from "../../src/main/view-keys";

const key = (k: string, more: Partial<Input> = {}): Input =>
  ({
    type: "keyDown",
    key: k,
    meta: false,
    control: false,
    alt: false,
    shift: false,
    ...more,
  }) as Input;

function watch(inside = true) {
  let now = 1_000;
  const out = vi.fn();
  const palette = vi.fn();
  const handle = viewKeys({ insideView: () => inside, out, palette, now: () => now });
  const press = (input: Input) => {
    const event = { preventDefault: vi.fn() };
    handle(event, input);
    return event.preventDefault.mock.calls.length > 0;
  };
  return { press, out, palette, later: (ms: number) => (now += ms) };
}

describe("keys inside a view", () => {
  it("passes the first Escape and keeps the second, bringing focus out", () => {
    const { press, out, later } = watch();
    expect(press(key("Escape"))).toBe(false);
    later(ESCAPE_TWICE_MS - 1);
    expect(press(key("Escape"))).toBe(true);
    expect(out).toHaveBeenCalledOnce();
  });

  it("treats two Escapes far apart, or with a key between, as two first ones", () => {
    const { press, out, later } = watch();
    press(key("Escape"));
    later(ESCAPE_TWICE_MS + 1);
    expect(press(key("Escape"))).toBe(false);
    press(key("a"));
    expect(press(key("Escape"))).toBe(false);
    expect(out).not.toHaveBeenCalled();
  });

  it("hands Cmd+K to the window and never Cmd+Return", () => {
    const { press, palette } = watch();
    expect(press(key("k", { meta: true }))).toBe(true);
    expect(palette).toHaveBeenCalledOnce();
    expect(press(key("Enter", { meta: true }))).toBe(false);
  });

  it("does nothing while focus is outside a view", () => {
    const { press, out, palette } = watch(false);
    press(key("Escape"));
    expect(press(key("Escape"))).toBe(false);
    expect(press(key("k", { meta: true }))).toBe(false);
    expect(out).not.toHaveBeenCalled();
    expect(palette).not.toHaveBeenCalled();
  });

  it("knows a view's frame: a sealed app page under the window's own", () => {
    const pages = new SealedPages();
    const view = pages.serveApp("<p>view</p>", { connect: [], resource: [] });
    expect(isViewFrame({ url: view, parent: {} as never })).toBe(true);
    expect(isViewFrame({ url: view, parent: null })).toBe(false);
    expect(isViewFrame({ url: "file:///index.html", parent: {} as never })).toBe(false);
    expect(isViewFrame(null)).toBe(false);
  });

  it("leaves a Canvas or a web page Atlas made to its own keys: only a view's frame is a view", () => {
    const page = new SealedPages().serve("<p>a Canvas or a web page</p>");
    expect(isViewFrame({ url: page, parent: {} as never })).toBe(false);
  });
});
