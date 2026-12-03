// Atlas updates itself on Linux only when it runs from its own AppImage: APPIMAGE alone can be left
// over from another AppImage that started it (a terminal or editor running as one). Reopened, it
// starts that AppImage again once it has ended.
import { spawn } from "node:child_process";
import { chmodSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { ownAppImage, reopenAppImage } from "../../src/main/appimage";

const MOUNT = "/tmp/.mount_AtlasXy12";

describe("whether Atlas runs from its own AppImage", () => {
  it("is its own when the AppImage runtime mounted the folder Atlas runs from", () => {
    const env = { APPIMAGE: "/home/me/Atlas.AppImage", APPDIR: MOUNT };
    expect(ownAppImage(env, `${MOUNT}/Atlas`)).toBe("/home/me/Atlas.AppImage");
  });

  it.each([
    ["no AppImage at all", {}, "/opt/Atlas/Atlas"],
    [
      "another AppImage's, left in the environment",
      { APPIMAGE: "/home/me/Editor.AppImage", APPDIR: "/tmp/.mount_Editor9" },
      "/opt/Atlas/Atlas",
    ],
    ["an AppImage named with no mount", { APPIMAGE: "/home/me/Atlas.AppImage" }, `${MOUNT}/Atlas`],
    [
      "a mount that only starts with the same letters",
      { APPIMAGE: "/home/me/Atlas.AppImage", APPDIR: MOUNT },
      `${MOUNT}9/Atlas`,
    ],
  ])("is not, with %s", (_, env, execPath) => {
    expect(ownAppImage(env, execPath)).toBeNull();
  });
});

describe("reopening Atlas from its own AppImage", () => {
  it("starts the AppImage with Atlas's arguments once this Atlas has ended", async () => {
    const folder = mkdtempSync(join(tmpdir(), "atlas-reopen-"));
    const started = join(folder, "started");
    const image = join(folder, "Atlas.AppImage");
    writeFileSync(image, `#!/bin/sh\necho "$@" > ${started}\n`);
    chmodSync(image, 0o755);
    const atlas = spawn("sleep", ["0.5"]);
    const ended = new Promise((resolve) => atlas.on("exit", resolve));
    const env = { APPIMAGE: image, APPDIR: dirname(process.execPath) };

    expect(reopenAppImage(env, process.execPath, ["--no-sandbox", "--x"], atlas.pid ?? 0)).toBe(
      true,
    );

    await new Promise((resolve) => setTimeout(resolve, 200));
    expect(existsSync(started)).toBe(false);
    await ended;
    await vi.waitFor(() => expect(readFileSync(started, "utf8")).toBe("--no-sandbox --x\n"), {
      timeout: 3000,
    });
  });

  it("does nothing when Atlas doesn't run from its own AppImage", () => {
    expect(reopenAppImage({}, "/opt/Atlas/Atlas", [], process.pid)).toBe(false);
  });
});
