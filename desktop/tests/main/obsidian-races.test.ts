// Concurrent filesystem changes at the vault boundary must not leak content or discard a user's
// save.
import {
  mkdtemp,
  mkdir,
  readFile,
  realpath,
  rm,
  writeFile,
  access,
  readdir,
} from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { obsidian } from "../../src/main/obsidian/notes";

let interrupted: string | undefined;
let saveDuringPublication: string | undefined;
let saveBeforeCommit: string | undefined;
let replaceOnOpen: { folder: string; outside: string; suffix?: string } | undefined;
let replaceAfterCheck: { file: string; folder: string; outside: string } | undefined;
vi.mock("node:fs/promises", async (load) => {
  const fs = await load<typeof import("node:fs/promises")>();
  async function replaceParent(path: string): Promise<void> {
    if (!replaceOnOpen || !path.endsWith(replaceOnOpen.suffix ?? ".md")) return;
    const swap = replaceOnOpen;
    replaceOnOpen = undefined;
    await fs.rename(swap.folder, swap.folder + "-old");
    await fs.symlink(swap.outside, swap.folder);
  }
  return {
    ...fs,
    open: async (...args: Parameters<typeof fs.open>) => {
      await replaceParent(args[0].toString());
      return fs.open(...args);
    },
    writeFile: async (...args: Parameters<typeof fs.writeFile>) => {
      await replaceParent(args[0].toString());
      return fs.writeFile(...args);
    },
    rename: async (from: string, to: string) => {
      if (saveBeforeCommit && (from === saveBeforeCommit || to === saveBeforeCommit)) {
        const note = saveBeforeCommit;
        saveBeforeCommit = undefined;
        await fs.writeFile(note, "Rep newer edit\n");
      }
      await fs.rename(from, to);
      if (from === interrupted) {
        interrupted = undefined;
        throw new Error("process terminated");
      }
    },
    link: async (from: string, to: string) => {
      if (to === saveDuringPublication && from.endsWith(".tmp")) {
        saveDuringPublication = undefined;
        await fs.writeFile(to, "Rep saved during publication\n");
      }
      return fs.link(from, to);
    },
    lstat: async (path: string) => {
      const result = await fs.lstat(path);
      if (replaceAfterCheck?.file === path) {
        const swap = replaceAfterCheck;
        replaceAfterCheck = undefined;
        await fs.rename(swap.folder, swap.folder + "-old");
        await fs.symlink(swap.outside, swap.folder);
      }
      return result;
    },
  };
});

let root: string;
let vault: string;
beforeEach(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), "atlas-vault-race-")));
  vault = join(root, "vault");
  await mkdir(vault);
});
afterEach(async () => {
  saveBeforeCommit = undefined;
  interrupted = undefined;
  saveDuringPublication = undefined;
  replaceAfterCheck = undefined;
  replaceOnOpen = undefined;
  await rm(root, { recursive: true, force: true });
});

it("preserves a rep save arriving as Atlas commits an append", async () => {
  const note = join(vault, "Pilot.md");
  await writeFile(note, "Read version\n");
  const tools = obsidian({ vault: () => vault });
  const read = await tools["obsidian.read"]({ path: "Pilot.md" });
  saveBeforeCommit = note;
  await expect(
    tools["obsidian.write"]({
      path: "Pilot.md",
      vault_id: read.vault_id,
      operation: "append",
      text: "Atlas append\n",
      old_text: null,
      fingerprint: read.fingerprint,
    }),
  ).rejects.toThrow(/changed/);
  expect(await readFile(note, "utf8")).toBe("Rep newer edit\n");
});

it("refuses an ancestor replaced with an escaping symlink after its path check", async () => {
  const folder = join(vault, "Folder");
  const outside = join(root, "outside");
  await mkdir(folder);
  await mkdir(outside);
  await writeFile(join(folder, "Secret.md"), "authorized note");
  await writeFile(join(outside, "Secret.md"), "outside private content");
  replaceAfterCheck = { file: join(folder, "Secret.md"), folder, outside };
  const tools = obsidian({ vault: () => vault });
  await expect(tools["obsidian.read"]({ path: "Folder/Secret.md" })).rejects.toThrow();
});

it("recovers an interrupted publication on the next requested read", async () => {
  const note = join(vault, "Pilot.md");
  await writeFile(note, "Original note\n");
  const tools = obsidian({ vault: () => vault });
  const read = await tools["obsidian.read"]({ path: "Pilot.md" });
  interrupted = note;
  await expect(
    tools["obsidian.write"]({
      path: "Pilot.md",
      vault_id: read.vault_id,
      operation: "append",
      text: "Append\n",
      old_text: null,
      fingerprint: read.fingerprint,
    }),
  ).rejects.toThrow();
  const recovered = await tools["obsidian.read"]({ path: "Pilot.md" });
  expect(recovered.text).toBe("Original note\n");
});

it("never replaces a rep save made while publishing the new note", async () => {
  const note = join(vault, "Pilot.md");
  await writeFile(note, "Original note\n");
  const tools = obsidian({ vault: () => vault });
  const read = await tools["obsidian.read"]({ path: "Pilot.md" });
  saveDuringPublication = note;
  await expect(
    tools["obsidian.write"]({
      path: "Pilot.md",
      vault_id: read.vault_id,
      operation: "append",
      text: "Append\n",
      old_text: null,
      fingerprint: read.fingerprint,
    }),
  ).rejects.toThrow(/current save was kept/);
  expect((await tools["obsidian.read"]({ path: "Pilot.md" })).text).toBe(
    "Rep saved during publication\n",
  );
});

it("refuses creation when an ancestor changes before opening without writing outside content", async () => {
  const folder = join(vault, "Folder");
  const outside = join(root, "outside");
  await mkdir(folder);
  await mkdir(outside);
  const tools = obsidian({ vault: () => vault });
  const search = await tools["obsidian.search"]({
    query: "",
    limit: 20,
    cursor: null,
    vault_id: null,
  });
  replaceOnOpen = { folder, outside };
  await expect(
    tools["obsidian.write"]({
      path: "Folder/New.md",
      vault_id: search.vault_id,
      operation: "create",
      text: "Authorized content",
      old_text: null,
      fingerprint: null,
    }),
  ).rejects.toThrow();
  await expect(access(join(outside, "New.md"))).rejects.toThrow();
});

it("refuses staging when its ancestor changes without leaking the edit outside the vault", async () => {
  const folder = join(vault, "Folder");
  const outside = join(root, "outside");
  await mkdir(folder);
  await mkdir(outside);
  await writeFile(join(folder, "Pilot.md"), "Original note\n");
  const tools = obsidian({ vault: () => vault });
  const read = await tools["obsidian.read"]({ path: "Folder/Pilot.md" });
  replaceOnOpen = { folder, outside, suffix: ".tmp" };
  await expect(
    tools["obsidian.write"]({
      path: "Folder/Pilot.md",
      vault_id: read.vault_id,
      operation: "append",
      text: "Authorized edit",
      old_text: null,
      fingerprint: read.fingerprint,
    }),
  ).rejects.toThrow();
  expect(await readdir(outside)).toEqual([]);
  expect(await readFile(join(folder + "-old", "Pilot.md"), "utf8")).toBe("Original note\n");
});
