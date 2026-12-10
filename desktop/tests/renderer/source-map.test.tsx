// Domain EngineApi defaults (api/backs.ts, api/person.ts): shipped APIs talk directly to Engine.
import { beforeEach, describe, expect, it } from "vitest";
import type { EngineClient } from "../../src/renderer/api";
import { backsApi } from "../../src/renderer/api/backs";
import { remindersApi } from "../../src/renderer/api/person";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

beforeEach(() => {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
});

describe("domain engine APIs", () => {
  it("backs briefs directly from the engine and allows per-engine proactivity overrides", () => {
    const engine = {} as EngineClient;
    expect(backsApi.of(engine)).toEqual({ proactivity: import.meta.env.DEV, briefs: true });
    backsApi.override(engine, { proactivity: false });
    expect(backsApi.of(engine)).toEqual({ proactivity: false, briefs: true });
    backsApi.override(engine, { proactivity: true });
    expect(backsApi.of(engine)).toEqual({ proactivity: true, briefs: true });
  });

  it("provides empty reminders until a backend exists", async () => {
    const engine = {} as EngineClient;
    expect(await remindersApi.of(engine).reminders("person-1")).toEqual([]);
  });
});
