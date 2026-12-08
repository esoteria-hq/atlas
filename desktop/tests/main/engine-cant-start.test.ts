// Why Atlas on this computer stopped as it started: the words the engine left in the profile
// (atlas/vault_key_needed.py), which main hands the window while Atlas can't be reached. An Atlas
// on another computer leaves none here, so a stale file in this profile never speaks for it.
import { mkdtempSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const SAID =
  "The Vault key is missing. /home/dana/.atlas holds sign-ins or Vault items sealed with its" +
  " Vault key.";

let home = "";

function atlasAt(serverUrl: string): void {
  writeFileSync(join(home, "client.json"), JSON.stringify({ server_url: serverUrl, token: "t" }));
}

async function cantStart(): Promise<{ said: string; at: number } | null> {
  const { engineCantStart } = await import("../../src/main/engine-cant-start");
  return engineCantStart();
}

beforeEach(() => {
  home = mkdtempSync(join(tmpdir(), "atlas-home-"));
  vi.stubEnv("HOME", home);
  vi.stubEnv("ATLAS_HOME", home);
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe("why Atlas on this computer didn't start", () => {
  it("is the words the engine left in the profile, and when it left them", async () => {
    atlasAt("http://127.0.0.1:8700");
    const note = join(home, "engine-cant-start.txt");
    writeFileSync(note, `${SAID}\n`);
    const left = new Date("2026-12-07T09:30:00Z");
    utimesSync(note, left, left);

    expect(await cantStart()).toEqual({ said: SAID, at: left.getTime() });
  });

  it("is nothing once an engine started and took them away", async () => {
    atlasAt("http://127.0.0.1:8700");

    expect(await cantStart()).toBeNull();
  });

  it("is nothing for an Atlas on another computer", async () => {
    atlasAt("http://mac-mini.local:8700");
    writeFileSync(join(home, "engine-cant-start.txt"), `${SAID}\n`);

    expect(await cantStart()).toBeNull();
  });
});
