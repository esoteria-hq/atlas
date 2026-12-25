// The edges the preload builds window.atlas from (preload/edge.ts).
import { describe, expect, it, vi } from "vitest";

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

it("every file under preload/edges/ declares its edges, each channel once", () => {
  const edges = readEdgeFiles(FILES);
  expect(edges.length).toBeGreaterThan(0);
  expect(new Set(edges.map((each) => each.name)).size).toBe(edges.length);
});

describe("a mistake in the catalog names its fix", () => {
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
});

it("a member wired to main passes on the arguments it declares, and no more", async () => {
  vi.clearAllMocks();
  told.length = 0;
  const window = buildBridge([edge("dock", { setBadge: send("dock:badge", 1) })], pipe);
  const dock = window["dock"] as { setBadge(...given: unknown[]): void };
  dock.setBadge(3, "past what it declares");
  expect(told).toEqual(["send dock:badge [3]"]);
});
