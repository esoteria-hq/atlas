// Continuous divider drags coalesce view-resize messages; initial connect and Expand send at once.
import { afterEach, expect, it, vi } from "vitest";
import type { FromViewer } from "../../src/renderer/app/screen/page-frames";
import { openScreenView } from "../../src/renderer/app/screen/page-view";

function decodeView(data: Uint8Array): FromViewer | null {
  if (data[0] !== 0x41) return null;
  const len = new DataView(data.buffer, data.byteOffset, data.byteLength).getUint32(1);
  const header = JSON.parse(new TextDecoder().decode(data.subarray(5, 5 + len))) as Record<
    string,
    unknown
  >;
  return { type: "view", ...(header as Omit<Extract<FromViewer, { type: "view" }>, "type">) };
}

function fakeElement() {
  return {
    tabIndex: 0,
    style: { cssText: "", cursor: "" },
    dataset: {} as Record<string, string>,
    value: "",
    autocomplete: "",
    spellcheck: false,
    setAttribute() {},
    append() {},
    remove() {},
    focus() {},
    blur() {},
    addEventListener() {},
    getBoundingClientRect: () => ({ width: 0, height: 0 }),
  };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("debounces small divider drags and sends large Expand jumps immediately", () => {
  vi.useFakeTimers();
  const sent: Uint8Array[] = [];
  const hooks: { onOpen?: () => void; triggerResize?: () => void } = {};
  class FakeSocket {
    static OPEN = 1;
    readyState = 1;
    binaryType = "blob";
    send(data: Uint8Array) {
      sent.push(new Uint8Array(data));
    }
    close() {}
    addEventListener(name: string, fn: () => void) {
      if (name === "open") hooks.onOpen = fn;
    }
  }
  class FakeResizeObserver {
    constructor(cb: () => void) {
      hooks.triggerResize = cb;
    }
    observe() {}
    disconnect() {}
  }

  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
  vi.stubGlobal("document", {
    createElement: () => fakeElement(),
    activeElement: null,
  });
  vi.stubGlobal("window", {
    atlas: { platform: "darwin" },
    devicePixelRatio: 2,
    addEventListener() {},
  });

  let box = { width: 500, height: 640 };
  const target = fakeElement();
  target.getBoundingClientRect = () => box;

  const view = openScreenView(target as unknown as HTMLElement, "ws://127.0.0.1/screen", []);
  hooks.onOpen?.();
  expect(sent.map(decodeView)).toEqual([
    { type: "view", width: 500, height: 640, scale: 2, keys: "mac" },
  ]);

  for (const w of [492, 484, 476, 468, 460]) {
    box = { width: w, height: 640 };
    hooks.triggerResize?.();
  }
  expect(sent).toHaveLength(1);

  vi.advanceTimersByTime(150);
  expect(sent.map(decodeView)).toEqual([
    { type: "view", width: 500, height: 640, scale: 2, keys: "mac" },
    { type: "view", width: 460, height: 640, scale: 2, keys: "mac" },
  ]);

  box = { width: 1120, height: 640 };
  hooks.triggerResize?.();
  expect(sent.map(decodeView).at(-1)).toEqual({
    type: "view",
    width: 1120,
    height: 640,
    scale: 2,
    keys: "mac",
  });

  view.disconnect();
});
