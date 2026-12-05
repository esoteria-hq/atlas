// What window.atlas does, member by member, held to a recording (window-atlas-pin.txt): the real
// preload builds it over a stand-in ipcRenderer that answers each channel in words of its own, and
// each line says what one member sent main, on which channel and of which kind, and what it gave
// back. Each call is made with no arguments and with three, so a member that passes on more or
// fewer than it declares shows. What the preload does as it loads is recorded too: a throw there
// leaves the page with no window.atlas.
import { afterEach, expect, it, vi } from "vitest";

const RE_RECORD = "bun run test tests/main/window-atlas-pin.test.ts --update-snapshots";

const KEYS = {
  dictate: { code: "Fn", keycode: 63, modifiers: [] },
  compose: { code: "KeyK", keycode: 40, modifiers: ["option", "command"] },
  dictateMode: "hold",
  composeMode: "hold",
};
/** Words main hands the window, taken before they run out (year 2100). */
const WORDS = { id: "w1", words: "draft it", takeBy: 4_102_444_800_000 };

type Listener = (event: unknown, ...values: unknown[]) => void;
const ops: string[] = [];
const listeners = new Map<string, Set<Listener>>();
let syncAnswers: Record<string, unknown> = {};
let exposed: unknown;

vi.mock("electron", () => ({
  ipcRenderer: {
    sendSync: (channel: string, ...args: unknown[]) => {
      ops.push(`sendSync ${channel} ${JSON.stringify(args)}`);
      return syncAnswers[channel];
    },
    invoke: async (channel: string, ...args: unknown[]) => {
      ops.push(`invoke ${channel} ${JSON.stringify(args)}`);
      return `answer on ${channel}`;
    },
    send: (channel: string, ...args: unknown[]) => {
      ops.push(`send ${channel} ${JSON.stringify(args)}`);
    },
    on: (channel: string, listener: Listener) => {
      ops.push(`on ${channel}`);
      listeners.set(channel, new Set([...(listeners.get(channel) ?? []), listener]));
    },
    off: (channel: string, listener: Listener) => {
      const had = listeners.get(channel)?.delete(listener) ?? false;
      ops.push(`off ${channel}${had ? "" : " (a listener it never added)"}`);
    },
  },
  contextBridge: {
    exposeInMainWorld: (key: string, api: unknown) => {
      ops.push(`expose ${key}`);
      exposed = api;
    },
  },
}));

const platform = Object.getOwnPropertyDescriptor(process, "platform");
afterEach(() => {
  if (platform) Object.defineProperty(process, "platform", platform);
});

/** window.atlas as one run's preload builds it (main answering `verifyRun` to its asks), one
 * line per thing it does. */
async function recorded(verifyRun: boolean): Promise<string[]> {
  vi.resetModules();
  ops.length = 0;
  listeners.clear();
  exposed = undefined;
  syncAnswers = {
    "atlas:developer": verifyRun,
    "atlas:verify-run": verifyRun,
    "atlas:keys-now": KEYS,
    "atlas:drafts-read": { drafts: { a: { text: "t", files: [] } }, error: null },
  };
  Object.defineProperty(process, "platform", { value: "darwin" });
  try {
    await import("../../src/preload/index");
  } catch (error) {
    ops.push(thrown(error));
  }
  const lines = ops.splice(0).map((op) => `as it loads: ${op}`);
  for (const [channel, heard] of listeners)
    for (const listener of heard) {
      listener({}, `told on ${channel}`);
      lines.push(`main tells ${channel} as it loads: ${ops.splice(0).join("; ") || "nothing"}`);
    }
  for (const [path, value] of members(exposed, "")) lines.push(...(await used(path, value)));
  return lines.sort();
}

function members(value: unknown, path: string): [string, unknown][] {
  if (typeof value === "object" && value !== null)
    return Object.entries(value).flatMap(([key, each]) =>
      members(each, path ? `${path}.${key}` : key),
    );
  return [[path, value]];
}

/** What calling one member does: with no arguments and with three, or, for a subscription, with
 * a listener (and two arguments past it), main telling what it added, and its unsubscribe. */
async function used(path: string, member: unknown): Promise<string[]> {
  if (typeof member !== "function") return [`${path} is ${JSON.stringify(member)}`];
  const call = (...args: unknown[]): unknown => Reflect.apply(member, undefined, args);
  if (/^on[A-Z]/.test(path.split(".").at(-1) ?? "")) {
    const heard: unknown[] = [];
    const listener = (...values: unknown[]) => {
      heard.push(values);
      return path === "compose.onHeard" ? Promise.resolve({ kind: "done" }) : undefined;
    };
    const before = new Map([...listeners].map(([channel, set]) => [channel, new Set(set)]));
    const stop = call(listener, "extra 1", "extra 2");
    const subscribed = ops.splice(0).join("; ");
    for (const [channel, set] of listeners)
      for (const added of set)
        if (!before.get(channel)?.has(added))
          added({}, channel === "compose:heard" ? WORDS : `told on ${channel}`, "told too");
    await settled();
    const told = ops.splice(0).join("; ") || "nothing";
    if (typeof stop === "function") stop();
    return [
      `${path}(listener): ${subscribed}; main telling it: ${told}, heard ${JSON.stringify(heard)}; unsubscribing: ${ops.splice(0).join("; ")}`,
    ];
  }
  const lines: string[] = [];
  for (const args of [[], path === "keys.choose" ? [KEYS, "b", "c"] : ["a", "b", "c"]]) {
    let gave: string;
    try {
      gave = shown(await call(...args));
    } catch (error) {
      gave = thrown(error);
    }
    await settled();
    lines.push(`${path}(${args.length} arguments): ${ops.splice(0).join("; ")} -> ${gave}`);
  }
  return lines;
}

/** A thrown error as the recording keeps it: its class, and that it carries its own message. The
 * message's wording is the JavaScript engine's (V8 in the app, JavaScriptCore under bun test), so
 * this checks the message is the error's own and not empty, rather than pinning its words. */
function thrown(error: unknown): string {
  if (!(error instanceof Error)) return `throws ${String(error)}`;
  expect(error.message).not.toBe("");
  expect(String(error)).toBe(`${error.name}: ${error.message}`);
  return `throws ${error.name} with its message`;
}

function shown(value: unknown): string {
  return typeof value === "function" ? "a function" : (JSON.stringify(value) ?? "undefined");
}

const settled = () => new Promise((resolve) => setTimeout(resolve, 5));

it("window.atlas does, member by member, what its recording says", async () => {
  const now = [
    "== a verify run",
    ...(await recorded(true)),
    "== a user's run",
    ...(await recorded(false)),
  ].join("\n");
  await expect(
    `${now}\n`,
    "window.atlas does what its recording doesn't say (the lines marked +). If you meant it (a " +
      "member added or renamed, a call that takes another argument), re-record from desktop/ " +
      `with \`${RE_RECORD}\` and commit tests/main/window-atlas-pin.txt with the change. If you ` +
      "didn't, a member now sends main something else: fix its edge (src/preload/edges/) until " +
      "this passes",
  ).toMatchFileSnapshot("./window-atlas-pin.txt");
});
