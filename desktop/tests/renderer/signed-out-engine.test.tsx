// A computer signed out keeps its server but has no key (client.json loses its token), so the
// app doesn't dial the engine's chat socket at all: every dial would be refused (live 2026-11-07:
// 47 refused sockets in a few minutes after Sign out). The website dials with no key: its cookie
// carries it.
import { afterEach, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import type { AtlasBridge } from "../../src/preload/bridge";
import { createEngineClient } from "../../src/renderer/api";

afterEach(() => {
  vi.unstubAllGlobals();
});

function keyless(platform: AtlasBridge["platform"]): string[] {
  const dialled: string[] = [];
  vi.stubGlobal(
    "WebSocket",
    class {
      constructor(url: string) {
        dialled.push(url);
      }
      addEventListener(): void {}
      close(): void {}
    },
  );
  const bridge: Partial<AtlasBridge> = {
    platform,
    connection: () => Promise.resolve({ serverUrl: "https://atlas.example", token: "" }),
  };
  window.atlas = bridge as AtlasBridge;
  return dialled;
}

it("a signed-out computer opens no chat socket and says it isn't set up", async () => {
  const dialled = keyless("darwin");
  const engine = createEngineClient();

  engine.start();
  await eventually(() => expect(engine.state).toBe("not-set-up"));

  expect(dialled).toEqual([]);
  engine.close();
});

it("the website dials its own socket with no key", async () => {
  const dialled = keyless("web");
  const engine = createEngineClient();

  engine.start();
  await eventually(() => expect(dialled).toEqual(["wss://atlas.example/ws"]));
  engine.close();
});
