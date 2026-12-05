// Who serves each of the window's reads (api/source-map.ts): each group's servers give that
// group's members and no other's, and a packaged build reads no sample data.
import { beforeEach, describe, expect, it } from "vitest";
import type { EngineClient } from "../../src/renderer/api";
import { engineConnectors } from "../../src/renderer/api/engine-connectors";
import {
  type Build,
  GROUPS,
  SERVED,
  sourcesFor,
  type Wiring,
} from "../../src/renderer/api/source-map";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

// Building the sources asks nothing of the engine; only calling a read would.
const engine = {} as EngineClient;
const BUILDS: readonly Build[] = ["packaged", "dev", "tests"];

beforeEach(() => {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
});

/** The groups whose servers give each member. */
function owners(): Map<string, Set<string>> {
  const wiring: Wiring = {
    engine,
    connectors: engineConnectors({ engine, openSignIn: async () => undefined }),
  };
  const found = new Map<string, Set<string>>();
  for (const [group, servers] of Object.entries(GROUPS)) {
    const each: Partial<Record<string, (wiring: Wiring) => object>> = servers;
    for (const server of Object.values(each))
      for (const key of Object.keys(server?.(wiring) ?? {}))
        found.set(key, new Set([...(found.get(key) ?? []), group]));
  }
  return found;
}

describe("the source map", () => {
  it("serves each member from one group only, whichever server serves it", () => {
    const found = owners();
    const shared = [...found].filter(([, groups]) => groups.size > 1).map(([key]) => key);
    expect(shared).toEqual([]);
    for (const build of BUILDS)
      for (const key of Object.keys(sourcesFor({ engine, build })))
        expect(key === "backs" || found.has(key), `${key} in ${build}`).toBe(true);
  });

  it("never shows sample data in a packaged build", () => {
    const sampled = Object.entries(SERVED).filter(([, by]) => by.packaged === "sample");
    expect(sampled.map(([group]) => group)).toEqual([]);
  });

  it("backs briefs where the engine serves the documents, and proactivity where the build does", () => {
    expect(sourcesFor({ engine, build: "packaged" }).backs).toEqual({
      proactivity: false,
      briefs: true,
    });
    expect(sourcesFor({ engine, build: "dev" }).backs).toEqual({ proactivity: true, briefs: true });
    expect(sourcesFor({ engine, build: "tests", served: { documents: "empty" } }).backs).toEqual({
      proactivity: true,
    });
  });
});
