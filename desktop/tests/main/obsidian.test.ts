// Obsidian note operations through the device request boundary, using real temporary vaults.
import { execFileSync } from "node:child_process";
import {
  mkdtemp,
  mkdir,
  readFile,
  realpath,
  rm,
  symlink,
  utimes,
  writeFile,
} from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { answerer } from "../../src/main/device/asks";
import { vaultConnection } from "../../src/main/obsidian/connection";
import { hiddenForAsk } from "../../src/main/obsidian/hidden";
import { readThisDevice, writeThisDevice } from "../../src/main/device/this-device";
import { obsidian } from "../../src/main/obsidian/notes";
import { SYMLINKS_REFUSED } from "./symlinks";

let root: string;
let vault: string;
beforeEach(async () => {
  root = await mkdtemp(join(tmpdir(), "atlas-obsidian-"));
  vault = join(root, "vault");
  await mkdir(vault);
  await mkdir(join(vault, ".git"));
  await writeFile(
    join(vault, "Pilot.md"),
    "---\ntags: [sales]\n---\n# Pilot\n\nMeet [[Priya]] in November.\n",
  );
});
afterEach(async () => rm(root, { recursive: true, force: true }));

const notes = () => obsidian({ vault: () => vault, hidden: async () => false });

describe("Obsidian on demand", () => {
  it("finds and reads notes in a Git-backed selected vault", async () => {
    const tools = notes();
    const found = await tools["obsidian.search"]({ query: "Priya", limit: 20, cursor: null });
    expect(found.notes.map((note) => note.path)).toEqual(["Pilot.md"]);
    const read = await tools["obsidian.read"]({ path: "Pilot.md" });
    expect(read.text).toContain("tags: [sales]");
    expect(read.text).toContain("[[Priya]]");
    expect(read.fingerprint).toMatch(/^[a-f0-9]{64}$/);
  });

  it("finds words with either apostrophe or quotes, as editors write curly ones", async () => {
    await writeFile(join(vault, "Call.md"), "Priya’s team wants the “pilot” plan.\n");
    const tools = notes();

    const found = await tools["obsidian.search"]({
      query: `priya's "pilot"`,
      limit: 20,
      cursor: null,
    });

    expect(found.notes.map((note) => [note.path, note.snippet])).toEqual([
      ["Call.md", "Priya’s team wants the “pilot” plan.\n"],
    ]);
  });
});

it("creates without clobbering, then appends and edits while preserving frontmatter and links", async () => {
  const tools = notes();
  const read = await tools["obsidian.read"]({ path: "Pilot.md" });
  const made = await tools["obsidian.write"]({
    path: "Meetings/Friday.md",
    vault_id: read.vault_id,
    operation: "create",
    text: "# Friday\n",
    old_text: null,
    fingerprint: null,
  });
  expect(await readFile(join(vault, "Meetings/Friday.md"), "utf8")).toBe("# Friday\n");
  await expect(
    tools["obsidian.write"]({
      path: made.path,
      vault_id: read.vault_id,
      operation: "create",
      text: "overwrite",
      old_text: null,
      fingerprint: null,
    }),
  ).rejects.toThrow(/already exists/);
  const appended = await tools["obsidian.write"]({
    path: "Pilot.md",
    vault_id: read.vault_id,
    operation: "append",
    text: "Next call Friday.\n",
    old_text: null,
    fingerprint: read.fingerprint,
  });
  await tools["obsidian.write"]({
    path: "Pilot.md",
    vault_id: read.vault_id,
    operation: "edit",
    text: "December",
    old_text: "November",
    fingerprint: appended.fingerprint,
  });
  expect(await readFile(join(vault, "Pilot.md"), "utf8")).toBe(
    "---\ntags: [sales]\n---\n# Pilot\n\nMeet [[Priya]] in December.\nNext call Friday.\n",
  );
});

it("refuses stale edits and a vault changed since the read", async () => {
  const tools = notes();
  const read = await tools["obsidian.read"]({ path: "Pilot.md" });
  await writeFile(join(vault, "Pilot.md"), "The rep edited this.");
  const edit = {
    path: "Pilot.md",
    vault_id: read.vault_id,
    operation: "edit" as const,
    text: "December",
    old_text: "November",
    fingerprint: read.fingerprint,
  };
  await expect(tools["obsidian.write"](edit)).rejects.toThrow(/changed/);
  expect(await readFile(join(vault, "Pilot.md"), "utf8")).toBe("The rep edited this.");
  vault = join(root, "another");
  await mkdir(vault);
  await expect(tools["obsidian.write"](edit)).rejects.toThrow(/vault changed/);
});

it.skipIf(SYMLINKS_REFUSED)(
  "rejects traversal, hidden content and escaping symlinks for reads and writes",
  async () => {
    const tools = notes();
    const read = await tools["obsidian.read"]({ path: "Pilot.md" });
    await writeFile(join(root, "Secret.md"), "private");
    await symlink(join(root, "Secret.md"), join(vault, "Outside.md"));
    for (const path of ["../Secret.md", ".obsidian/settings.md", "Outside.md", "C:\\Secret.md"]) {
      await expect(tools["obsidian.read"]({ path })).rejects.toThrow();
      await expect(
        tools["obsidian.write"]({
          path,
          vault_id: read.vault_id,
          operation: "create",
          text: "changed",
          old_text: null,
          fingerprint: null,
        }),
      ).rejects.toThrow();
    }
    expect(await readFile(join(root, "Secret.md"), "utf8")).toBe("private");
  },
);

it("does nothing when the connector is switched off", async () => {
  const answer = answerer(() => [], notes());
  await expect(
    answer({ type: "ask", id: "1", method: "obsidian.read", params: { path: "Pilot.md" } }),
  ).rejects.toThrow(/switched off/);
});

it("remembers the chosen vault on Windows restart and cancellation preserves the connection", async () => {
  const path = join(root, "device.json");
  let device = readThisDevice(path, () => "windows-one", "win32");
  let chosen: string | undefined = vault;
  let switches = 0;
  const connection = vaultConnection({
    path: () => device.obsidianVault,
    connected: () => device.connectors.includes("obsidian"),
    chooseFolder: async () => chosen,
    remember: (vaultPath, connected) => {
      device = { ...device, obsidianVault: vaultPath, connectors: connected ? ["obsidian"] : [] };
      writeThisDevice(device, path);
    },
    switched: () => {
      switches += 1;
    },
  });
  expect((await connection.connect()).connected).toBe(true);
  device = readThisDevice(path, () => "different", "win32");
  expect(device.deviceId).toBe("windows-one");
  expect((await connection.read()).vault).toBe(await realpath(vault));
  chosen = undefined;
  expect((await connection.connect()).connected).toBe(true);
  expect(switches).toBe(1);
  await connection.disconnect();
  device = readThisDevice(path, () => "different", "win32");
  expect(device.connectors).toEqual([]);
  expect(device.obsidianVault).toBe(await realpath(vault));
});

it("paginates across folders and refuses a cursor bound to a different vault", async () => {
  const tools = notes();
  await mkdir(join(vault, "A"));
  await writeFile(join(vault, "A.md"), "first");
  await writeFile(join(vault, "A", "B.md"), "second");
  const first = await tools["obsidian.search"]({ query: "", limit: 1, cursor: null });
  expect(first.notes.map((note) => note.path)).toEqual(["A.md"]);
  const second = await tools["obsidian.search"]({
    query: "",
    limit: 1,
    cursor: first.next_cursor,
    vault_id: first.vault_id,
  });
  expect(second.notes.map((note) => note.path)).toEqual(["A/B.md"]);
  vault = join(root, "other");
  await mkdir(vault);
  await expect(
    tools["obsidian.search"]({
      query: "",
      limit: 1,
      cursor: second.next_cursor,
      vault_id: first.vault_id,
    }),
  ).rejects.toThrow(/vault changed/);
});

it("excludes Windows Hidden attributes from search, read and creation", async () => {
  await mkdir(join(vault, "Private"));
  await writeFile(join(vault, "Private", "Hidden.md"), "hidden content");
  const tools = obsidian({
    vault: () => vault,
    hidden: async (paths) => paths.some((path) => /[\\/]Private(?:[\\/]|$)/.test(path)),
  });
  const found = await tools["obsidian.search"]({ query: "", limit: 20, cursor: null });
  expect(found.notes.map((note) => note.path)).toEqual(["Pilot.md"]);
  await expect(tools["obsidian.read"]({ path: "Private/Hidden.md" })).rejects.toThrow(/hidden/);
  await expect(
    tools["obsidian.write"]({
      path: "Private/New.md",
      vault_id: found.vault_id,
      operation: "create",
      text: "new content",
      old_text: null,
      fingerprint: null,
    }),
  ).rejects.toThrow(/hidden/);
  await expect(readFile(join(vault, "Private", "New.md"))).rejects.toThrow();
});

it.skipIf(process.platform !== "win32")(
  "reads the Windows Hidden attribute on real files",
  async () => {
    const folder = await realpath(vault);
    const secret = join(folder, "Private.md");
    await writeFile(secret, "private note");
    execFileSync("attrib.exe", ["+H", secret], { windowsHide: true });

    const hidden = hiddenForAsk();
    expect(await hidden([folder, secret])).toBe(true);
    expect(await hidden([folder, join(folder, "Pilot.md")])).toBe(false);
  },
  60_000,
);

it("filters by modified_after and returns recently edited notes newest first", async () => {
  await mkdir(join(vault, "Projects"));
  const oldPath = join(vault, "A-Old.md");
  const midPath = join(vault, "Projects", "Mid.md");
  const newPath = join(vault, "Z-New.md");
  await writeFile(oldPath, "old content");
  await writeFile(midPath, "mid content");
  await writeFile(newPath, "new content");
  const tOld = new Date("2026-10-08T08:00:00Z");
  const tMid = new Date("2026-10-10T10:00:00Z");
  const tNew = new Date("2026-10-10T11:30:00Z");
  await utimes(join(vault, "Pilot.md"), tOld, tOld);
  await utimes(oldPath, tOld, tOld);
  await utimes(midPath, tMid, tMid);
  await utimes(newPath, tNew, tNew);

  const found = await notes()["obsidian.search"]({
    query: "",
    limit: 10,
    cursor: null,
    modified_after: "2026-10-10T09:00:00Z",
  });

  expect(found.notes.map((note) => note.path)).toEqual(["Z-New.md", "Projects/Mid.md"]);
  expect(found.more).toBe(false);
  expect(found.next_cursor).toBeNull();
});
