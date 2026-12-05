// Files' folders Atlas may not open yet: never asked for by the user's press and no Full Disk
// Access. A path in one is refused for permission, so the engine says where the user allows it,
// and the folder itself is never opened.
import { mkdirSync, mkdtempSync, realpathSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import type { DeviceAsk } from "../../src/contract/generated";
import { answerer } from "../../src/main/device/asks";
import { macFiles } from "../../src/main/mac-files/files";
import { ON_WINDOWS } from "./posix-only";

/** A Mac whose Desktop holds plan.md, which Files has on but Atlas may not open. */
function lockedMac() {
  const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-home-")));
  mkdirSync(join(home, "Desktop"));
  writeFileSync(join(home, "Desktop/plan.md"), "plan");
  return answerer(
    () => ["mac_files"],
    macFiles({
      home,
      foldersOn: () => ["desktop"],
      foldersOpen: () => false,
      spotlight: { changed: async () => [], sized: async () => [], pages: async () => new Map() },
      notDownloaded: async () => new Set(),
    }),
  );
}

describe("a folder Atlas may not open yet", () => {
  it.skipIf(ON_WINDOWS)("refuses a path in it, or the folder itself, for permission", async () => {
    const answer = lockedMac();

    for (const [path, folder] of [
      ["~/Desktop/plan.md", false],
      ["~/Desktop/", true],
    ] as const) {
      const ask: DeviceAsk = {
        type: "ask",
        id: "1",
        method: "files.scope",
        params: { path, folder },
      };
      await expect(answer(ask)).rejects.toMatchObject({
        code: "no_permission",
        message: expect.stringContaining("Allow Atlas into it in System Settings"),
      });
    }
  });
});
