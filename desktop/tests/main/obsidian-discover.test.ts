// Obsidian auto-discovery from obsidian.json and 1-click vault connection.
import { mkdir, mkdtemp, realpath, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { vaultConnection } from "../../src/main/obsidian/connection";
import { discoverVaults, obsidianConfigPath } from "../../src/main/obsidian/discover";

let root = "";

beforeEach(async () => {
  root = await mkdtemp(join(tmpdir(), "atlas-obsidian-discover-"));
});

afterEach(async () => {
  if (root) await rm(root, { recursive: true, force: true });
});

describe("obsidianConfigPath", () => {
  it("resolves Obsidian's config path for macOS, Windows, and Linux", () => {
    expect(obsidianConfigPath("darwin", {}, "/Users/dana")).toBe(
      "/Users/dana/Library/Application Support/obsidian/obsidian.json",
    );
    expect(
      obsidianConfigPath(
        "win32",
        { APPDATA: "C:\\Users\\dana\\AppData\\Roaming" },
        "C:\\Users\\dana",
      ),
    ).toBe(join("C:\\Users\\dana\\AppData\\Roaming", "obsidian", "obsidian.json"));
    expect(obsidianConfigPath("linux", {}, "/home/dana")).toBe(
      "/home/dana/.config/obsidian/obsidian.json",
    );
    expect(obsidianConfigPath("linux", { XDG_CONFIG_HOME: "/home/dana/.xdg" }, "/home/dana")).toBe(
      "/home/dana/.xdg/obsidian/obsidian.json",
    );
  });
});

describe("discoverVaults", () => {
  it("returns existing vaults sorted with open first then most recent, skipping missing and duplicate paths", async () => {
    const work = join(root, "Work");
    const personal = join(root, "Personal");
    const archive = join(root, "Archive");
    const notADir = join(root, "file.txt");
    const alias = join(root, "WorkAlias");
    await mkdir(work);
    await mkdir(personal);
    await mkdir(archive);
    await writeFile(notADir, "hello");
    await symlink(work, alias);

    const configFile = join(root, "obsidian.json");
    await writeFile(
      configFile,
      JSON.stringify({
        vaults: {
          a: { path: archive, ts: 100 },
          b: { path: personal, ts: 300, open: true },
          c: { path: work, ts: 200 },
          d: { path: alias, ts: 150 },
          e: { path: join(root, "DeletedVault"), ts: 500, open: true },
          f: { path: notADir, ts: 400 },
        },
      }),
    );

    const found = await discoverVaults(configFile);
    expect(found).toEqual([
      { name: "Personal", path: await realpath(personal), open: true },
      { name: "Work", path: await realpath(work), open: false },
      { name: "Archive", path: await realpath(archive), open: false },
    ]);
  });

  it("returns an empty list when obsidian.json is missing or invalid", async () => {
    expect(await discoverVaults(join(root, "nope.json"))).toEqual([]);
    const broken = join(root, "broken.json");
    await writeFile(broken, "{not-json");
    expect(await discoverVaults(broken)).toEqual([]);
  });
});

describe("vaultConnection 1-click auto-connect", () => {
  it("connects a discovered vault directly without opening the folder picker", async () => {
    const vault = join(root, "Sales");
    await mkdir(vault);
    const resolved = await realpath(vault);
    let device = { obsidianVault: undefined as string | undefined, connected: false };
    const chooseFolder = vi.fn(async () => undefined);
    let switched = 0;

    const connection = vaultConnection({
      path: () => device.obsidianVault,
      connected: () => device.connected,
      chooseFolder,
      discover: async () => [{ name: "Sales", path: resolved, open: true }],
      remember: (path, connected) => {
        device = { obsidianVault: path, connected };
      },
      switched: () => {
        switched += 1;
      },
    });

    const before = await connection.read();
    expect(before.connected).toBe(false);
    expect(before.discovered).toEqual([{ name: "Sales", path: resolved, open: true }]);

    const after = await connection.connect(resolved);
    expect(chooseFolder).not.toHaveBeenCalled();
    expect(after).toEqual({
      connected: true,
      vault: resolved,
      problem: null,
      discovered: [{ name: "Sales", path: resolved, open: true }],
    });
    expect(switched).toBe(1);
  });

  it("refuses direct connect for paths outside discovered vaults and falls back to the folder picker", async () => {
    const allowed = join(root, "Notes");
    const arbitrary = join(root, "OtherFolder");
    await mkdir(allowed);
    await mkdir(arbitrary);
    const allowedReal = await realpath(allowed);
    let device = { obsidianVault: undefined as string | undefined, connected: false };
    const chooseFolder = vi.fn(async () => allowedReal);

    const connection = vaultConnection({
      path: () => device.obsidianVault,
      connected: () => device.connected,
      chooseFolder,
      discover: async () => [{ name: "Notes", path: allowedReal, open: true }],
      remember: (path, connected) => {
        device = { obsidianVault: path, connected };
      },
      switched: () => undefined,
    });

    const state = await connection.connect(arbitrary);
    expect(chooseFolder).toHaveBeenCalledOnce();
    expect(state.vault).toBe(allowedReal);
  });

  it("falls back to the folder picker pre-opened at a discovered vault when direct read fails", async () => {
    const missing = join(root, "ProtectedVault");
    const granted = join(root, "GrantedVault");
    await mkdir(granted);
    const grantedReal = await realpath(granted);
    let device = { obsidianVault: undefined as string | undefined, connected: false };
    const chooseFolder = vi.fn(async () => grantedReal);

    const connection = vaultConnection({
      path: () => device.obsidianVault,
      connected: () => device.connected,
      chooseFolder,
      discover: async () => [{ name: "ProtectedVault", path: missing, open: true }],
      remember: (path, connected) => {
        device = { obsidianVault: path, connected };
      },
      switched: () => undefined,
    });

    const state = await connection.connect(missing);
    expect(chooseFolder).toHaveBeenCalledWith(missing);
    expect(state.connected).toBe(true);
    expect(state.vault).toBe(grantedReal);
  });

  it("opens the folder picker when connect() is called without a vault path", async () => {
    const vault = join(root, "Custom");
    await mkdir(vault);
    const resolved = await realpath(vault);
    let device = { obsidianVault: undefined as string | undefined, connected: false };
    const chooseFolder = vi.fn(async () => resolved);

    const connection = vaultConnection({
      path: () => device.obsidianVault,
      connected: () => device.connected,
      chooseFolder,
      discover: async () => [{ name: "Custom", path: resolved, open: true }],
      remember: (path, connected) => {
        device = { obsidianVault: path, connected };
      },
      switched: () => undefined,
    });

    const state = await connection.connect();
    expect(chooseFolder).toHaveBeenCalledWith(resolved);
    expect(state.connected).toBe(true);
  });
});
