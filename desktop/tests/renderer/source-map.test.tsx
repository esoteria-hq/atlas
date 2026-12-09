// Engine sources wiring (api/engine-sources.ts): shipped sources talk directly to EngineClient.
import { beforeEach, describe, expect, it } from "vitest";
import type { EngineClient } from "../../src/renderer/api";
import { engineSources } from "../../src/renderer/api/engine-sources";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

const engine = {} as EngineClient;

beforeEach(() => {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
});

describe("engineSources", () => {
  it("backs briefs directly from the engine and keeps proactivity off by default", () => {
    expect(engineSources(engine).backs).toEqual({ proactivity: false, briefs: true });
    expect(engineSources(engine, { proactivity: true }).backs).toEqual({
      proactivity: true,
      briefs: true,
    });
  });

  it("provides empty reminders until a backend exists", async () => {
    const sources = engineSources(engine);
    expect(await sources.reminders("person-1")).toEqual([]);
  });
});
