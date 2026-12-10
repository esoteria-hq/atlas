// The Screen's picture of Atlas's Chrome: page messages from a stand-in socket fed the service's
// shared examples (cloud_computer/tests/page_screen_frames.json), and what the user does sent back.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import { MAX_TEXT } from "../../src/renderer/app/screen/page-frames";
import { CLIPBOARD_TEXT_LIMIT } from "../../src/shared/clipboard";

vi.unmock("../../src/renderer/app/screen/page-view");
const { openScreenView } = await vi.importActual<
  typeof import("../../src/renderer/app/screen/page-view")
>("../../src/renderer/app/screen/page-view");

type Bytes = string | { repeat: string; times: number } | Bytes[];
type Fields = { type: string; [field: string]: unknown };
const EXAMPLES = JSON.parse(
  readFileSync(resolve(__dirname, "../../../cloud_computer/tests/page_screen_frames.json"), "utf8"),
) as { messages: { name: string; message: Fields; hex: Bytes }[] };

function hexOf(value: Bytes): string {
  if (Array.isArray(value)) return value.map(hexOf).join("");
  if (typeof value === "object") return hexOf(value.repeat).repeat(value.times);
  return value.replaceAll(" ", "");
}

const example = (name: string) => {
  const found = EXAMPLES.messages.find((each) => each.name === name);
  if (!found) throw new Error(`no example named ${name}`);
  return found;
};
const bytesOf = (name: string) => Buffer.from(hexOf(example(name).hex), "hex");

const JPEG = Buffer.from(example("a frame of the page").message.jpeg as string, "hex");

function message(kind: number, header: object, body: Uint8Array = new Uint8Array(0)): Uint8Array {
  const raw = Buffer.from(JSON.stringify(header));
  const out = Buffer.alloc(5 + raw.length + body.length);
  out[0] = kind;
  out.writeUInt32BE(raw.length, 1);
  raw.copy(out, 5);
  Buffer.from(body).copy(out, 5 + raw.length);
  return out;
}
const frame = (seq: number) => message(0x01, { seq }, JPEG);
const copied = (text: string) => message(0x03, { text });

const FROM_VIEWER: Record<number, string> = {
  0x41: "view",
  0x42: "pointer",
  0x43: "key",
  0x44: "text",
  0x45: "copy",
  0x46: "nav",
  0x47: "tab",
  0x48: "dialog_answer",
  0x49: "find",
  0x4a: "zoom",
};

function read(data: Uint8Array): Fields {
  const bytes = Buffer.from(data);
  const length = bytes.readUInt32BE(1);
  const type = FROM_VIEWER[bytes[0] ?? 0];
  if (!type) throw new Error(`kind ${bytes[0]} isn't the viewer's`);
  return { type, ...JSON.parse(bytes.subarray(5, 5 + length).toString("utf8")) };
}

class StandInSocket extends EventTarget {
  static readonly OPEN = 1;
  static opened: StandInSocket[] = [];
  readyState = 0;
  binaryType = "blob";
  readonly sent: Fields[] = [];
  constructor(
    readonly url: string,
    readonly protocols: string[],
  ) {
    super();
    StandInSocket.opened.push(this);
  }
  open() {
    this.readyState = StandInSocket.OPEN;
    this.dispatchEvent(new Event("open"));
  }
  send(data: Uint8Array) {
    this.sent.push(read(data));
  }
  receive(bytes: Uint8Array) {
    const data = Uint8Array.from(bytes).buffer;
    this.dispatchEvent(new MessageEvent("message", { data }));
  }
  close() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.dispatchEvent(new CloseEvent("close"));
  }
}

let resized: (() => void)[] = [];
let painted: { size: [number, number]; done: () => void }[] = [];
let written: string[] = [];
let size: [number, number] = [1600, 900];

beforeEach(() => {
  StandInSocket.opened = [];
  resized = [];
  painted = [];
  written = [];
  size = [1600, 900];
  vi.stubGlobal("WebSocket", StandInSocket);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(changed: () => void) {
        resized.push(changed);
      }
      observe() {}
      disconnect() {}
    },
  );
  vi.stubGlobal("createImageBitmap", () => {
    const [width, height] = size;
    return new Promise((done) =>
      painted.push({ size: [width, height], done: () => done({ width, height, close() {} }) }),
    );
  });
  vi.stubGlobal("devicePixelRatio", 2);
  window.atlas = {
    platform: "darwin",
    clipboard: {
      readText: () => Promise.resolve(""),
      writeText: (text: string) => {
        written.push(text);
        return Promise.resolve(true);
      },
    },
  } as Partial<AtlasBridge> as AtlasBridge;
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

const box = (left: number, top: number, width: number, height: number) =>
  ({
    left,
    top,
    width,
    height,
    right: left + width,
    bottom: top + height,
    x: left,
    y: top,
  }) as DOMRect;

async function opened({ held = true } = {}) {
  const target = document.createElement("div");
  target.getBoundingClientRect = () => box(0, 0, 704, 440);
  document.body.append(target);
  const view = openScreenView(target, "ws://engine/screen", ["atlas.ticket"]);
  const socket = StandInSocket.opened.at(-1) as StandInSocket;
  const canvas = view.canvas as HTMLCanvasElement;
  canvas.getBoundingClientRect = () => box(0, 0, 800, 800);
  const field = target.querySelector("textarea") as HTMLTextAreaElement;
  const clipped: [string, number, number][] = [];
  view.onClipped((way, typed, whole) => clipped.push([way, typed, whole]));
  view.setViewOnly(!held);
  socket.open();
  const input = () => socket.sent.filter((sent) => sent.type !== "view");
  const show = async (seq: number) => {
    socket.receive(frame(seq));
    await settle();
  };
  return { target, view, socket, canvas, field, clipped, input, show };
}

async function settle() {
  for (let i = 0; i < 5; i++) {
    for (const each of painted.splice(0)) each.done();
    await Promise.resolve();
  }
}

const press = (on: Element, type: string, init: MouseEventInit) =>
  on.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, ...init }));
const key = (on: Element, init: KeyboardEventInit, type = "keydown") => {
  const event = new KeyboardEvent(type, { bubbles: true, cancelable: true, ...init });
  on.dispatchEvent(event);
  return event;
};
function clipboardEvent(on: Element, type: "copy" | "cut" | "paste", text = "") {
  const event = new Event(type, { bubbles: true, cancelable: true });
  Object.defineProperty(event, "clipboardData", { value: { getData: () => text } });
  on.dispatchEvent(event);
  return event;
}

describe("the page view", () => {
  it("opens the engine's socket and sends the pane's size, pixel ratio and Mac keys first", async () => {
    const { socket } = await opened();

    expect(socket.url).toBe("ws://engine/screen");
    expect(socket.protocols).toEqual(["atlas.ticket"]);
    expect(socket.binaryType).toBe("arraybuffer");
    expect(socket.sent).toEqual([example("the pane's size and a Mac's keys").message]);
  });

  it("sends the pane's size once the socket opens when it was measured while the socket connected", () => {
    const target = document.createElement("div");
    target.getBoundingClientRect = () => box(0, 0, 704, 440);
    document.body.append(target);
    openScreenView(target, "ws://engine/screen", ["atlas.ticket"]);
    const socket = StandInSocket.opened.at(-1) as StandInSocket;

    for (const changed of resized) changed();
    socket.open();

    expect(socket.sent).toEqual([example("the pane's size and a Mac's keys").message]);
  });

  it("debounces small resizes and sends large jumps at once with a PC's keys off a Mac", async () => {
    vi.useFakeTimers();
    window.atlas = { ...window.atlas, platform: "win32" };
    vi.stubGlobal("devicePixelRatio", 1.25);
    const { target, socket } = await opened();
    const before = socket.sent.length;

    target.getBoundingClientRect = () => box(0, 0, 780, 480);
    for (const changed of resized) changed();
    target.getBoundingClientRect = () => box(0, 0, 820, 510);
    for (const changed of resized) changed();
    expect(socket.sent).toHaveLength(before);

    vi.advanceTimersByTime(120);
    expect(socket.sent).toHaveLength(before + 1);

    target.getBoundingClientRect = () => box(0, 0, 1056, 660);
    for (const changed of resized) changed();
    expect(socket.sent).toHaveLength(before + 2);
    expect(socket.sent.at(-1)).toEqual(example("a PC's pane at a fractional pixel ratio").message);
  });

  it("caps scale to maxScale when requested for inline previews", () => {
    const target = document.createElement("div");
    target.getBoundingClientRect = () => box(0, 0, 704, 440);
    document.body.append(target);
    openScreenView(target, "ws://engine/screen", ["atlas.ticket"], { maxScale: 1 });
    const socket = StandInSocket.opened.at(-1) as StandInSocket;
    socket.open();
    expect(socket.sent.at(-1)).toMatchObject({ type: "view", width: 704, height: 440, scale: 1 });
  });

  it("throttles rapid mousemove bursts and delivers the final resting pointer position", async () => {
    vi.useFakeTimers();
    const { canvas, input, show } = await opened();
    await show(1);

    press(canvas, "mousemove", { clientX: 200, clientY: 300 });
    press(canvas, "mousemove", { clientX: 220, clientY: 300 });
    press(canvas, "mousemove", { clientX: 240, clientY: 300 });
    expect(input()).toHaveLength(1);

    vi.advanceTimersByTime(50);
    expect(input()).toHaveLength(2);
    expect(input().at(-1)).toMatchObject({ type: "pointer", action: "move" });
  });

  it("paints only the newest frame and aims a press at the frame on screen, letterboxed", async () => {
    const { socket, canvas, input } = await opened();

    socket.receive(frame(5));
    socket.receive(frame(6));
    socket.receive(frame(7));
    await settle();
    expect(canvas.width).toBe(1600);
    press(canvas, "mousedown", { clientX: 400, clientY: 175 + 450 / 4, button: 0, detail: 1 });

    expect(input()).toEqual([example("a left press on frame 7").message]);
  });

  it("paints a frame once, and the newest after it once it's done", async () => {
    const { socket } = await opened();
    const made: number[] = [];
    vi.stubGlobal("createImageBitmap", () => {
      made.push(made.length);
      return new Promise((done) =>
        painted.push({ size, done: () => done({ width: 10, height: 10, close() {} }) }),
      );
    });

    socket.receive(frame(5));
    socket.receive(frame(6));
    socket.receive(frame(7));
    await settle();

    expect(made).toHaveLength(2);
  });

  it("sends nothing for a press on the black bars around the picture", async () => {
    const { canvas, input, show } = await opened();
    await show(1);

    press(canvas, "mousedown", { clientX: 400, clientY: 100, button: 0, detail: 1 });

    expect(input()).toEqual([]);
  });

  it("sends a wheel turned with Shift, in CSS pixels, at the picture's edge", async () => {
    const { canvas, input, show } = await opened();
    await show(12);

    canvas.dispatchEvent(
      new WheelEvent("wheel", {
        bubbles: true,
        cancelable: true,
        clientX: 100,
        clientY: 175 + 450,
        deltaY: 120.5,
        shiftKey: true,
      }),
    );

    expect(input()).toEqual([
      example("a wheel turned with Shift held, at the picture's bottom edge").message,
    ]);
  });

  it("sends a printable key with no Command as a key, and keeps it out of the field", async () => {
    const { field, input } = await opened();

    const down = key(field, { key: "a", code: "KeyA", keyCode: 65 } as KeyboardEventInit);
    key(field, { key: "a", code: "KeyA", keyCode: 65 } as KeyboardEventInit, "keyup");

    expect(down.defaultPrevented).toBe(true);
    expect(input()).toEqual([
      {
        type: "key",
        action: "down",
        key: "a",
        code: "KeyA",
        keyCode: 65,
        modifiers: 0,
        repeat: false,
        location: 0,
      },
      {
        type: "key",
        action: "up",
        key: "a",
        code: "KeyA",
        keyCode: 65,
        modifiers: 0,
        repeat: false,
        location: 0,
      },
    ]);
  });

  it("sends Command-A on a Mac as a key", async () => {
    const { field, input } = await opened();

    key(field, { key: "a", code: "KeyA", keyCode: 65, metaKey: true } as KeyboardEventInit);

    expect(input()).toEqual([example("Command-A on a Mac").message]);
  });

  it("sends AltGr's character on Windows as a key with Control and Alt, for the page to type", async () => {
    window.atlas = { ...window.atlas, platform: "win32" };
    const { field, input } = await opened();

    const down = key(field, {
      key: "@",
      code: "KeyQ",
      keyCode: 81,
      ctrlKey: true,
      altKey: true,
    } as KeyboardEventInit);

    expect(down.defaultPrevented).toBe(true);
    expect(input()).toEqual([example("AltGr-Q on a German Windows keyboard").message]);
  });

  it("sends what an input method composes as text, and none of its keys", async () => {
    const { field, input } = await opened();

    const composing = key(field, {
      key: "n",
      code: "KeyN",
      keyCode: 229,
      isComposing: true,
    } as KeyboardEventInit);
    field.value = "日本語";
    field.dispatchEvent(new CompositionEvent("compositionend", { bubbles: true, data: "日本語" }));
    field.dispatchEvent(new InputEvent("input", { bubbles: true, data: "日本語" }));

    expect(composing.defaultPrevented).toBe(false);
    expect(input()).toEqual([example("text an input method composed").message]);
    expect(field.value).toBe("");
  });

  it("sends a dead key's letter as text", async () => {
    const { field, input } = await opened();

    key(field, { key: "Dead", code: "KeyE", keyCode: 69, altKey: true } as KeyboardEventInit);
    field.value = "é";
    field.dispatchEvent(new InputEvent("input", { bubbles: true, data: "é" }));

    expect(input()).toEqual([{ type: "text", text: "é" }]);
  });

  it.each([
    ["darwin", { metaKey: true }],
    ["linux", { ctrlKey: true }],
  ] as const)(
    "leaves %s's copy, cut and paste keys to the clipboard's own events",
    async (platform, held) => {
      window.atlas = { ...window.atlas, platform };
      const { field, input } = await opened();

      const keys = ["c", "x", "v"].map((letter) => key(field, { key: letter, ...held }));

      expect(keys.map((each) => each.defaultPrevented)).toEqual([false, false, false]);
      expect(input().filter((sent) => sent.type === "key" && sent.key !== "Meta")).toEqual([]);
    },
  );

  it("cancels copy and cut and asks the page; the copied text goes to the clipboard", async () => {
    const { field, socket, input, clipped } = await opened();

    const copy = clipboardEvent(field, "copy");
    const cut = clipboardEvent(field, "cut");
    socket.receive(bytesOf("the selection copied out"));
    await settle();

    expect([copy.defaultPrevented, cut.defaultPrevented]).toEqual([true, true]);
    expect(input()).toEqual([example("copy").message, example("cut").message]);
    expect(written).toEqual(["Order #1234"]);
    expect(clipped).toEqual([]);
  });

  it("copies the most the clipboard takes and says the rest was cut short", async () => {
    const { socket, clipped } = await opened();

    socket.receive(copied("x".repeat(CLIPBOARD_TEXT_LIMIT + 10)));
    await settle();

    expect(written.map((text) => text.length)).toEqual([CLIPBOARD_TEXT_LIMIT]);
    expect(clipped).toEqual([["copied", CLIPBOARD_TEXT_LIMIT, CLIPBOARD_TEXT_LIMIT + 10]]);
  });

  it("pastes as text, the first 256 KiB of a longer paste, and says so", async () => {
    const { field, input, clipped } = await opened();

    const paste = clipboardEvent(field, "paste", "hunter2");
    clipboardEvent(field, "paste", "y".repeat(MAX_TEXT + 1));

    expect(paste.defaultPrevented).toBe(true);
    expect(input().map((sent) => (sent.text as string).length)).toEqual([7, MAX_TEXT]);
    expect(input()[0]).toEqual({ type: "text", text: "hunter2" });
    expect(clipped).toEqual([["pasted", MAX_TEXT, MAX_TEXT + 1]]);
  });

  it("sends nothing but its view while view-only, and leaves the clipboard's events alone", async () => {
    const { canvas, field, input, show } = await opened({ held: false });
    await show(1);

    press(canvas, "mousedown", { clientX: 400, clientY: 400, button: 0, detail: 1 });
    canvas.dispatchEvent(
      new WheelEvent("wheel", { bubbles: true, clientX: 400, clientY: 400, deltaY: 10 }),
    );
    key(field, { key: "a", code: "KeyA" });
    field.value = "é";
    field.dispatchEvent(new InputEvent("input", { bubbles: true }));
    const copy = clipboardEvent(field, "copy");
    const paste = clipboardEvent(field, "paste", "hunter2");

    expect(input()).toEqual([]);
    expect([copy.defaultPrevented, paste.defaultPrevented]).toEqual([false, false]);
  });

  it("lets keys past the fresh-press guard only while the user holds it", async () => {
    const { target, view } = await opened({ held: false });
    expect("keysPass" in target.dataset).toBe(false);

    view.setViewOnly(false);
    expect("keysPass" in target.dataset).toBe(true);
    view.setViewOnly(true);
    expect("keysPass" in target.dataset).toBe(false);
  });

  it("passes on Atlas's Chrome's word on itself", async () => {
    const { view, socket } = await opened();
    const heard: unknown[] = [];
    view.onStatus((status) => heard.push(status));

    socket.receive(bytesOf("Chrome runs and is open in a window too"));
    socket.receive(bytesOf("no Chrome runs for the task now"));

    expect(heard).toEqual([
      { chrome: "live", window: true },
      { chrome: "closed", window: false },
    ]);
  });

  it("passes on the shown tab's address, title and history", async () => {
    const { view, socket } = await opened();
    const heard: unknown[] = [];
    view.onPage((page) => heard.push(page));

    socket.receive(bytesOf("the page in front: its address and title"));

    expect(heard).toEqual([
      { url: "https://httpbin.org/forms/post", title: "Pizza order", back: true, forward: false },
    ]);
  });

  it("sends the browser bar's moves only while the user holds the page", async () => {
    const watched = await opened({ held: false });
    watched.view.nav("back");
    expect(watched.input()).toEqual([]);

    const { view, input } = await opened();
    view.nav("back");
    view.nav("reload");
    view.nav("go", "https://example.com/a b?q=1");

    expect(input()).toEqual([
      example("back").message,
      example("reload").message,
      example("an address the user typed").message,
    ]);
  });

  it("clears itself away and says it closed when the socket drops or sends what isn't a page message, never on disconnect", async () => {
    const first = await opened();
    let closed = 0;
    first.view.onClosed(() => closed++);
    first.socket.receive(new Uint8Array([0x01, 0, 0]));
    expect(closed).toBe(1);

    const second = await opened();
    second.view.onClosed(() => closed++);
    second.socket.close();
    expect(closed).toBe(2);
    expect(second.target.querySelector("canvas, textarea")).toBeNull();

    const third = await opened();
    third.view.onClosed(() => closed++);
    third.view.disconnect();
    expect(closed).toBe(2);
    expect(third.socket.readyState).toBe(3);
    expect(third.target.querySelector("canvas")).toBeNull();
  });

  it("forwards tabs, dialogs, tab actions, dialog answers, find, zoom, and mouse back/forward", async () => {
    const { view, socket, canvas, input, show } = await opened();
    const seenTabs: unknown[] = [];
    const seenDialogs: unknown[] = [];
    view.onTabs((tabs) => seenTabs.push(tabs));
    view.onDialog((dialog) => seenDialogs.push(dialog));

    socket.receive(bytesOf("tabs list"));
    socket.receive(bytesOf("dialog open"));
    expect(seenTabs).toHaveLength(1);
    expect(seenDialogs).toEqual([
      { kind: "confirm", message: "Submit?", defaultText: "", open: true },
    ]);

    view.tabAction("switch", "t1");
    view.answerDialog(true, "yes");
    view.find("invoice", true);
    view.zoom(1.25);
    await show(2);
    press(canvas, "mousedown", { clientX: 400, clientY: 300, button: 3 });
    press(canvas, "mousedown", { clientX: 400, clientY: 300, button: 4 });

    expect(input()).toEqual([
      { type: "tab", action: "switch", tabId: "t1", url: "" },
      { type: "dialog_answer", accept: true, text: "yes" },
      { type: "find", query: "invoice", forward: true },
      { type: "zoom", level: 1.25 },
      { type: "nav", action: "back", url: "" },
      { type: "nav", action: "forward", url: "" },
    ]);
  });

  it("does not wipe the clipboard when an empty copy arrives from the page", async () => {
    const { socket } = await opened();
    socket.receive(copied(""));
    expect(written).toEqual([]);
    socket.receive(copied("kept"));
    expect(written).toEqual(["kept"]);
  });

  it("paints crisp PNG frames on settle and updates/resets the CSS cursor", async () => {
    const { view, socket, canvas } = await opened();
    socket.receive(bytesOf("crisp png frame"));
    await settle();
    expect(canvas.width).toBe(1600);

    socket.receive(bytesOf("cursor pointer"));
    expect(canvas.style.cursor).toBe("pointer");

    view.setViewOnly(true);
    expect(canvas.style.cursor).toBe("");
  });
});
