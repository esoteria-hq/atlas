// Files' folders as one permission (`folderGrants`).
// Never opened before the user's press: a folder's first opening is what brings up macOS's prompt.
import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import type { MacFolder } from "../../src/preload/bridge";

vi.mock("electron", () => ({ app: { isPackaged: false }, shell: {} }));

const { folderGrants } = await import("../../src/main/permissions");

function home(there: readonly string[]) {
  const dir = mkdtempSync(join(tmpdir(), "atlas-folders-"));
  for (const folder of there) mkdirSync(join(dir, folder), { recursive: true });
  const asked = new Set<MacFolder>();
  const opened: MacFolder[] = [];
  const grants = folderGrants(
    dir,
    () => ["desktop", "documents", "downloads"],
    (folder) => {
      if (asked.has(folder)) opened.push(folder);
      return asked.has(folder);
    },
    (folders) => {
      for (const folder of folders) asked.add(folder);
    },
  );
  return { grants, asked, opened };
}

describe("Files' folders, as a permission", () => {
  it("reads not asked, and opens nothing, until the user presses", async () => {
    const { grants, opened } = home(["Desktop", "Documents", "Downloads"]);

    expect(await grants.state()).toBe("prompt");

    expect(opened).toEqual([]);
  });

  it("the press asks for every folder left in, one after another, and they read allowed", async () => {
    const { grants, asked } = home(["Desktop", "Documents", "Downloads"]);

    await grants.ask();

    expect([...asked]).toEqual(["desktop", "documents", "downloads"]);
    expect(await grants.state()).toBe("granted");
  });

  it("a folder that isn't on this Mac holds nothing up", async () => {
    const { grants } = home(["Desktop"]);

    await grants.ask();

    expect(await grants.state()).toBe("granted");
  });

  it("one folder asked for and the rest not is still not asked", async () => {
    const { grants, asked } = home(["Desktop", "Documents", "Downloads"]);
    asked.add("desktop");

    expect(await grants.state()).toBe("prompt");
  });
});
