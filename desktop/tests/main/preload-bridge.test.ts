// window.atlas reads what main answers at once (the keys, the saved drafts) as main says it, and
// an answer in another shape as nothing read, never as the shape it claims.
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import { defaultKeys, type KeyChoices, keptKeyChoices } from "../../src/shared/keys";

/** What main answers each synchronous ask with. */
const answers = new Map<string, unknown>();
const invocations: { channel: string; args: unknown[] }[] = [];
/** What the window told main, in order. */
const told: { channel: string; args: unknown[] }[] = [];
/** What hears each channel main sends on. */
const hearers = new Map<string, ((event: unknown, value: unknown) => void)[]>();
let exposed: AtlasBridge | undefined;

/** Main sends `value` on `channel`, as `webContents.send` does. */
const mainSends = (channel: string, value: unknown) =>
  hearers.get(channel)?.forEach((hear) => hear({}, value));

vi.mock("electron", () => ({
  ipcRenderer: {
    sendSync: (channel: string) => answers.get(channel),
    invoke: async (channel: string, ...args: unknown[]) => {
      invocations.push({ channel, args });
      return answers.get(channel);
    },
    send: (channel: string, ...args: unknown[]) => {
      told.push({ channel, args });
    },
    on: (channel: string, hear: (event: unknown, value: unknown) => void) => {
      hearers.set(channel, [...(hearers.get(channel) ?? []), hear]);
    },
    off: () => undefined,
  },
  contextBridge: {
    exposeInMainWorld: (_key: string, api: AtlasBridge) => {
      exposed = api;
    },
  },
}));

async function bridge(): Promise<AtlasBridge> {
  vi.resetModules();
  exposed = undefined;
  hearers.clear();
  told.length = 0;
  await import("../../src/preload/index");
  if (!exposed) throw new Error("the preload exposed no window.atlas");
  return exposed;
}

const CHOSEN: KeyChoices = {
  dictate: { code: "KeyD", keycode: 2, modifiers: ["option", "shift"] },
  compose: { code: "KeyK", keycode: 40, modifiers: ["option", "command"] },
  dictateMode: "tap",
  composeMode: "hold",
};

const FILE = { name: "quote.txt", type: "text/plain", modified: 42, bytes: new Uint8Array([65]) };

it("clipboard Copy uses the bounded main-process IPC channel", async () => {
  const atlas = await bridge();
  answers.set("atlas:clipboard-write-text", true);
  expect(await atlas.clipboard?.writeText("fixture callback URL")).toBe(true);
  expect(invocations.at(-1)).toEqual({
    channel: "atlas:clipboard-write-text",
    args: ["fixture callback URL"],
  });
});

it("the computer waking reaches the window as main hears it", async () => {
  const atlas = await bridge();
  let woke = 0;
  const stop = atlas.power?.onWake(() => (woke += 1));

  mainSends("atlas:wake", undefined);

  expect(woke).toBe(1);
  expect(stop).toBeTypeOf("function");
});

it("main's second Escape inside a view reaches the window on views:out (S31)", async () => {
  const atlas = await bridge();
  let out = 0;
  const stop = atlas.views?.onOut(() => (out += 1));

  mainSends("views:out", undefined);

  expect(out).toBe(1);
  expect(stop).toBeTypeOf("function");
});

it("the window gives the menu its Go list on menu:set-go (S3)", async () => {
  const atlas = await bridge();
  atlas.menu?.setGo([{ page: "sales", label: "Sales", key: "4" }]);
  expect(told.at(-1)).toEqual({
    channel: "menu:set-go",
    args: [[{ page: "sales", label: "Sales", key: "4" }]],
  });
});

describe("main asking the window to save its drafts before a quit or an update", () => {
  it("a page whose script never ran answers at once that it holds nothing unsaved", async () => {
    await bridge();

    mainSends("atlas:update-prepare", "save-1");

    expect(told).toEqual([{ channel: "atlas:update-prepared", args: ["save-1", null] }]);
  });

  it("a page that saves tells main at once it heard, and then its listener answers", async () => {
    const atlas = await bridge();
    const asked: string[] = [];
    atlas.updates.onPrepare((id) => asked.push(id));

    mainSends("atlas:update-prepare", "save-2");

    expect(asked).toEqual(["save-2"]);
    expect(told).toEqual([{ channel: "atlas:update-preparing", args: ["save-2"] }]);
  });

  it("a page whose listener left answers at once again", async () => {
    const atlas = await bridge();
    atlas.updates.onPrepare(() => undefined)();

    mainSends("atlas:update-prepare", "save-3");

    expect(told).toEqual([{ channel: "atlas:update-prepared", args: ["save-3", null] }]);
  });
});

describe("what main answers at once", () => {
  beforeEach(() => answers.clear());

  it("the keys the user chose, as main says them: in the form they are kept in", async () => {
    answers.set("atlas:keys-now", keptKeyChoices(CHOSEN));
    expect((await bridge()).keys.now()).toEqual(CHOSEN);
  });

  it("keys the user chose in another window reach this one in the form they are kept in", async () => {
    const atlas = await bridge();
    const heard: KeyChoices[] = [];
    atlas.keys.onChange((choices) => heard.push(choices));

    mainSends("atlas:keys-changed", keptKeyChoices(CHOSEN));

    expect(heard).toEqual([CHOSEN]);
    expect(atlas.keys.now()).toEqual(CHOSEN);
  });

  it("no keys from main, or keys in another shape, are the default keys", async () => {
    expect((await bridge()).keys.now()).toEqual(defaultKeys(process.platform));
    answers.set("atlas:keys-now", "fn");
    expect((await bridge()).keys.now()).toEqual(defaultKeys(process.platform));
  });

  it("the saved drafts with their attachments, as main read them", async () => {
    const read = { drafts: { session: { text: "Hi", files: [FILE] } }, error: null };
    answers.set("atlas:drafts-read", read);
    expect((await bridge()).drafts.read()).toEqual(read);
    const refused = { drafts: {}, error: "Drafts belong to the main window." };
    answers.set("atlas:drafts-read", refused);
    expect((await bridge()).drafts.read()).toEqual(refused);
  });

  it("no answer from main is no drafts", async () => {
    expect((await bridge()).drafts.read()).toEqual({ drafts: {}, error: null });
  });

  it.each([
    ["text", "Hi"],
    ["drafts that are a list", { drafts: [], error: null }],
    ["words that are not text", { drafts: { session: { text: 7, files: [] } }, error: null }],
    [
      "an attachment without its bytes",
      { drafts: { session: { text: "Hi", files: [{ ...FILE, bytes: "QQ==" }] } }, error: null },
    ],
  ])("drafts in another shape are none read, with why: %s", async (_, answer) => {
    answers.set("atlas:drafts-read", answer);
    expect((await bridge()).drafts.read()).toEqual({
      drafts: {},
      error: "Saved drafts could not be read.",
    });
  });
});
