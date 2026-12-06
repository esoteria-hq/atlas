// Where the desktop keeps this computer's Atlas files: ~/.atlas, or the profile ATLAS_HOME names.
import { existsSync, mkdtempSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const profile = () => mkdtempSync(join(tmpdir(), "atlas-home-"));

describe("the desktop's Atlas home", () => {
  // A stand-in home, so a write that misses ATLAS_HOME lands in a temp folder, never the real ~/.atlas.
  beforeEach(() => vi.stubEnv("HOME", profile()));

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("is ~/.atlas when ATLAS_HOME isn't set, as the engine's is", async () => {
    vi.stubEnv("ATLAS_HOME", "");
    const { atlasHome } = await import("../../src/main/atlas-home");
    expect(atlasHome()).toBe(join(homedir(), ".atlas"));
  });

  it("is absolute when ATLAS_HOME is relative, since Electron's setPath refuses a relative one", async () => {
    vi.stubEnv("ATLAS_HOME", "profiles/test");
    const { atlasHome } = await import("../../src/main/atlas-home");
    expect(atlasHome()).toBe(resolve("profiles/test"));
  });

  it("reads the server from the profile ATLAS_HOME names", async () => {
    const home = profile();
    writeFileSync(
      join(home, "client.json"),
      JSON.stringify({ server_url: "http://127.0.0.1:8711", token: "dev" }),
    );
    vi.stubEnv("ATLAS_HOME", home);
    const { readConnection } = await import("../../src/main/connection");
    expect(readConnection()).toEqual({ serverUrl: "http://127.0.0.1:8711", token: "dev" });
  });

  it("keeps onboarding finished in that profile", async () => {
    const home = profile();
    vi.stubEnv("ATLAS_HOME", home);
    const { readDesktopState, writeDesktopState } = await import("../../src/main/desktop-state");
    writeDesktopState({ onboarded: true, grantsSeen: [] });
    expect(existsSync(join(home, "desktop-state.json"))).toBe(true);
    expect((await readDesktopState()).onboarded).toBe(true);
  });

  it("keeps this device's switches in that profile", async () => {
    const home = profile();
    vi.stubEnv("ATLAS_HOME", home);
    const { readThisDevice, writeThisDevice } = await import("../../src/main/device/this-device");
    writeThisDevice(readThisDevice());
    expect(existsSync(join(home, "device.json"))).toBe(true);
  });
});
