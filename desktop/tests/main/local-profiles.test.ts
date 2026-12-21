import { mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, onTestFinished } from "vitest";
import { readConnection } from "../../src/main/connection";
import { localProfiles, type LocalProfilesPorts } from "../../src/main/local-profiles";

function makeTempRoot() {
  const dir = mkdtempSync(join(tmpdir(), "atlas-local-profiles-"));
  onTestFinished(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function setupHarness(
  rootHome: string,
  options: {
    selfHosted?: boolean;
    serverUrl?: string;
    hasAtlas?: boolean;
    healthReady?: boolean;
  } = {},
) {
  const clientFile = join(rootHome, "client.json");
  const serverUrl = options.serverUrl ?? "http://127.0.0.1:8700";
  writeFileSync(
    clientFile,
    JSON.stringify(
      {
        server_url: serverUrl,
        token: "default-token",
        ...(options.selfHosted !== false ? { self_hosted: true } : {}),
      },
      null,
      2,
    ),
    { mode: 0o600 },
  );

  const setupCalls: { dir: string; address: string; vaultKey: string | undefined }[] = [];
  const startedEngines: { dir: string; port: number; vaultKey: string | undefined }[] = [];
  const stoppedEngines: string[] = [];
  const runningPorts = new Set<number>();

  const ports: LocalProfilesPorts = {
    platform: "darwin",
    rootHome,
    clientFile,
    atlasBinary: async () => (options.hasAtlas === false ? null : "/fake/atlas"),
    pickPort: async (reserved) => {
      let port = 8701;
      while (reserved.has(port)) port += 1;
      return port;
    },
    runSetup: async ({ dir, address, vaultKey }) => {
      setupCalls.push({ dir, address, vaultKey });
      writeFileSync(
        join(dir, "client.json"),
        JSON.stringify(
          { server_url: address, token: `token-${address}`, self_hosted: true },
          null,
          2,
        ),
        { mode: 0o600 },
      );
      return 0;
    },
    startEngine: async ({ dir, port, vaultKey }) => {
      startedEngines.push({ dir, port, vaultKey });
      if (options.healthReady !== false) runningPorts.add(port);
      return 4242;
    },
    stopEngine: async (dir) => {
      stoppedEngines.push(dir);
      runningPorts.clear();
    },
    probeHealth: async (url) => {
      const parsed = new URL(url);
      const port = Number(parsed.port);
      return runningPorts.has(port);
    },
    pause: async () => undefined,
  };

  return {
    manager: localProfiles(ports),
    clientFile,
    setupCalls,
    startedEngines,
    stoppedEngines,
  };
}

describe("localProfiles", () => {
  it("reports unsupported on hosted or remote connections, or when atlas binary is missing", async () => {
    const hosted = setupHarness(makeTempRoot(), {
      selfHosted: false,
      serverUrl: "https://atlas.esoteria.ai",
    });
    expect((await hosted.manager.list()).supported).toBe(false);

    const remote = setupHarness(makeTempRoot(), {
      selfHosted: true,
      serverUrl: "http://100.64.0.9:8700",
    });
    expect((await remote.manager.list()).supported).toBe(false);

    const missing = setupHarness(makeTempRoot(), { hasAtlas: false });
    expect((await missing.manager.list()).supported).toBe(false);
  });

  it("creates isolated profiles with sealed Vault keys, unique ports, and validates names", async () => {
    const root = makeTempRoot();
    const { manager, setupCalls } = setupHarness(root);

    const initial = await manager.list();
    expect(initial.supported).toBe(true);
    expect(initial.activeId).toBe("default");
    expect(initial.profiles.map((p) => p.name)).toEqual(["Default"]);

    const empty = await manager.create("   ");
    expect(empty.ok).toBe(false);

    const created = await manager.create("Personal");
    expect(created.ok).toBe(true);
    if (!created.ok) return;
    expect(created.profile).toEqual({
      id: "personal",
      name: "Personal",
      active: false,
      isDefault: false,
      port: 8701,
    });

    expect(setupCalls).toHaveLength(1);
    expect(setupCalls[0]?.dir).toBe(join(root, "profiles", "personal"));
    expect(setupCalls[0]?.address).toBe("http://127.0.0.1:8701");
    expect(setupCalls[0]?.vaultKey).toMatch(/^[A-Za-z0-9_-]{43}=$/);

    const keysFile = join(root, "profiles", "personal", "keys.env");
    expect(readFileSync(keysFile, "utf8")).toContain(`ATLAS_VAULT_KEY=${setupCalls[0]?.vaultKey}`);
    if (process.platform !== "win32") expect(statSync(keysFile).mode & 0o777).toBe(0o600);

    const dup = await manager.create("personal");
    expect(dup.ok).toBe(false);

    const second = await manager.create("Client Work");
    expect(second.ok).toBe(true);
    if (!second.ok) return;
    expect(second.profile.id).toBe("client-work");
    expect(second.profile.port).toBe(8702);
  });

  it("renames default and custom profiles and rejects duplicates", async () => {
    const { manager } = setupHarness(makeTempRoot());
    await manager.create("Personal");

    const renamedDefault = await manager.rename("default", "Work");
    expect(renamedDefault.ok).toBe(true);
    const dup = await manager.rename("personal", "work");
    expect(dup.ok).toBe(false);

    const listed = await manager.list();
    expect(listed.profiles.map((p) => [p.id, p.name])).toEqual([
      ["default", "Work"],
      ["personal", "Personal"],
    ]);
  });

  it("switches to a custom profile by starting its engine and swapping client.json, then restores default", async () => {
    const root = makeTempRoot();
    const { manager, clientFile, startedEngines, stoppedEngines } = setupHarness(root);
    await manager.create("Personal");

    const switched = await manager.switchTo("personal");
    expect(switched.ok).toBe(true);
    expect(startedEngines).toHaveLength(1);
    expect(startedEngines[0]?.port).toBe(8701);
    expect(readConnection(clientFile)).toEqual({
      serverUrl: "http://127.0.0.1:8701",
      token: "token-http://127.0.0.1:8701",
      selfHosted: true,
    });
    expect((await manager.list()).activeId).toBe("personal");
    expect(manager.activeProfileTarget()).toEqual({
      id: "personal",
      dir: join(root, "profiles", "personal"),
      port: 8701,
    });

    const back = await manager.switchTo("default");
    expect(back.ok).toBe(true);
    expect(stoppedEngines).toEqual([join(root, "profiles", "personal")]);
    expect(readConnection(clientFile)).toEqual({
      serverUrl: "http://127.0.0.1:8700",
      token: "default-token",
      selfHosted: true,
    });
    expect((await manager.list()).activeId).toBe("default");
    expect(manager.activeProfileTarget()).toBeNull();
  });

  it("syncs signed-out token removal back to the active custom profile's client.json", async () => {
    const root = makeTempRoot();
    const { manager } = setupHarness(root);
    await manager.create("Personal");
    await manager.switchTo("personal");

    manager.syncSignedOutToken();
    const saved = readConnection(join(root, "profiles", "personal", "client.json"));
    expect(saved?.serverUrl).toBe("http://127.0.0.1:8701");
    expect(saved?.token).toBe("");
  });
});
