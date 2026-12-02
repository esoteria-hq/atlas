// The edges the preload builds window.atlas from (preload/edge.ts): every file under
// preload/edges/ reads, and a mistake in the catalog fails as a window loads, in words that name
// both files and the fix.
import { describe, expect, it, vi } from "vitest";
import { isRecord } from "../../src/shared/narrow";
import {
  buildBridge,
  custom,
  edge,
  invoke,
  type Pipe,
  readEdgeFiles,
  send,
} from "../../src/preload/edge";

const told: string[] = [];
const pipe: Pipe = {
  platform: "darwin",
  invoke: async (channel, ...args) => {
    told.push(`invoke ${channel.channel} ${JSON.stringify(args)}`);
    return undefined as never;
  },
  send: (channel, ...args) => void told.push(`send ${channel.channel} ${JSON.stringify(args)}`),
  sendSync: (channel) => void told.push(`sync ${channel.channel}`),
  on: (channel) => {
    told.push(`on ${channel.channel}`);
    return () => undefined;
  },
};

const reopen = invoke<() => Promise<void>>("atlas:reopen");

const FILES = import.meta.glob("../../src/preload/edges/*.ts", { eager: true });
const SOURCES: Record<string, string> = import.meta.glob("../../src/preload/edges/*.ts", {
  query: "?raw",
  import: "default",
  eager: true,
});

it("every file under preload/edges/ declares its edges, each channel once", () => {
  const edges = readEdgeFiles(FILES);
  expect(edges.length).toBeGreaterThan(0);
  expect(new Set(edges.map((each) => each.name)).size).toBe(edges.length);
});

/** Why each member an edge file builds isn't on window.atlas: its edge isn't exported, so the
 * preload, which builds from each file's exports, never sees it. */
function unexported(path: string, source: string, module: unknown): string[] {
  const exported = new Set(
    Object.values(module ?? {}).flatMap((each: unknown) =>
      isRecord(each) && each["kind"] === "edge" ? [each["name"]] : [],
    ),
  );
  const file = `preload/edges/${path.split("/").pop() ?? path}`;
  return [...source.matchAll(/\bedge\(\s*"(\w+)"/g)]
    .map(([, member]) => member)
    .filter((member) => !exported.has(member))
    .map(
      (member) =>
        `${file} builds window.atlas.${member} but doesn't export its edge, so the preload never builds it: write \`export const ${member}Edge = edge("${member}", …)\`.`,
    );
}

it("every edge a file under preload/edges/ builds is exported", () => {
  expect(
    Object.entries(SOURCES).flatMap(([path, source]) => unexported(path, source, FILES[path])),
  ).toEqual([]);
});

it("an edge a file builds and doesn't export is named, with its file", () => {
  const source =
    'export const openSignInEdge = edge("openSignIn", invoke("atlas:open-sign-in", 2));\n' +
    'const signInEdge = edge("signIn", { check: invoke("atlas:sign-in") });\n';
  const module = { openSignInEdge: edge("openSignIn", invoke("atlas:open-sign-in", 2)) };
  expect(unexported("../../src/preload/edges/sign-in.ts", source, module)).toEqual([
    'preload/edges/sign-in.ts builds window.atlas.signIn but doesn\'t export its edge, so the preload never builds it: write `export const signInEdge = edge("signIn", …)`.',
  ]);
});

describe("a mistake in the catalog names its fix", () => {
  it("two files declaring one channel", () => {
    const files = {
      "./edges/grants.ts": { grants: edge("thisDevice", invoke("atlas:reopen")) },
      "./edges/sign-in.ts": { signIn: edge("connection", invoke("atlas:reopen")) },
    };
    expect(() => readEdgeFiles(files)).toThrow(
      'preload/edges/grants.ts and preload/edges/sign-in.ts both declare "atlas:reopen" as an invoke: keep it in one edge and export it from there; the other asks on it from a custom part, as grants.reopen asks on signIn\'s (preload/edges/grants.ts).',
    );
  });

  it("one channel value two edges use is one declaration", () => {
    const files = {
      "./edges/a.ts": { a: edge("thisDevice", reopen) },
      "./edges/b.ts": {
        b: edge(
          "openSignIn",
          custom((wire) => () => wire.invoke(reopen)),
        ),
      },
    };
    expect(readEdgeFiles(files)).toHaveLength(2);
  });

  it("a send and a sync of one name, which main hears in one place", () => {
    const files = {
      "./edges/a.ts": { a: edge("dock", { setBadge: send("atlas:x", 1) }) },
      "./edges/b.ts": {
        b: edge(
          "developer",
          custom(() => true),
          { x: { kind: "sync", channel: "atlas:x" } },
        ),
      },
    };
    expect(() => readEdgeFiles(files)).toThrow(
      'preload/edges/a.ts and preload/edges/b.ts both declare "atlas:x" for main to hear (a send or a sync)',
    );
  });

  it("two files building one member", () => {
    const files = {
      "./edges/a.ts": { a: edge("thisDevice", invoke("atlas:a")) },
      "./edges/b.ts": { b: edge("thisDevice", invoke("atlas:b")) },
    };
    expect(() => readEdgeFiles(files)).toThrow(
      "preload/edges/a.ts and preload/edges/b.ts both build window.atlas.thisDevice: keep it in one of them.",
    );
  });

  it("a file with no edge", () => {
    expect(() => readEdgeFiles({ "./edges/empty.ts": { shape: {} } })).toThrow(
      'preload/edges/empty.ts exports no edge: export one, `export const <member>Edge = edge("<member>", { … })`, below the shape it adds to AtlasBridge (preload/edge.ts).',
    );
  });

  it("a custom part asking on a channel no edge declares", () => {
    const stray = invoke<() => Promise<string>>("atlas:stray");
    const window = buildBridge(
      [
        edge(
          "thisDevice",
          custom((wire) => () => wire.invoke(stray)),
        ),
      ],
      pipe,
    );
    const call = window["thisDevice"];
    expect(call).toBeTypeOf("function");
    expect(() => (call as () => unknown)()).toThrow(
      'window.atlas asks on "atlas:stray", which no edge declares: name it in its edge\'s third argument (preload/edge.ts), so main can answer it.',
    );
  });
});

it("a member wired to main passes on the arguments it declares, and no more", async () => {
  vi.clearAllMocks();
  told.length = 0;
  const window = buildBridge([edge("dock", { setBadge: send("dock:badge", 1) })], pipe);
  const dock = window["dock"] as { setBadge(...given: unknown[]): void };
  dock.setBadge(3, "past what it declares");
  expect(told).toEqual(["send dock:badge [3]"]);
});
