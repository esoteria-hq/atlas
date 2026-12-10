// Opening files on Windows and Linux desktop apps without advertising mac_files.
import { chmod, mkdir, mkdtemp, realpath, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { answerer, DeviceRefused } from "../../src/main/device/asks";
import { desktopFileOpen } from "../../src/main/mac-files/desktop-open";
import { isSecret, offLimitsOn } from "../../src/main/mac-files/off-limits";

describe("desktopFileOpen and non-Mac files.open routing", () => {
  let root = "";
  let home = "";
  let opened: Array<{ real: string; how: "app" | "finder" }> = [];

  beforeEach(async () => {
    root = await realpath(await mkdtemp(join(tmpdir(), "atlas-desktop-open-")));
    home = join(root, "home");
    await mkdir(join(home, "Documents"), { recursive: true });
    await mkdir(join(home, ".ssh"), { recursive: true });
    opened = [];
  });

  afterEach(async () => {
    await rm(root, { recursive: true, force: true });
  });

  function makeAnswerer(
    platform: NodeJS.Platform,
    switched: readonly ("obsidian" | "mac_files")[],
  ) {
    const handlers = desktopFileOpen({
      home,
      accountHome: home,
      atlasFolders: () => [join(root, "atlas-data")],
      open: async (real, how) => {
        opened.push({ real, how });
      },
      platform,
    });
    return answerer(() => switched, handlers, platform);
  }

  it("answers files.open on Linux and Windows even when mac_files is not switched on", async () => {
    await writeFile(join(home, "Documents/deck.pdf"), "%PDF");
    const ask = makeAnswerer("linux", []);

    const appRes = await ask({
      type: "ask",
      id: "1",
      method: "files.open",
      params: { path: "~/Documents/deck.pdf", how: "app" },
    });
    expect(appRes).toEqual({ path: "~/Documents/deck.pdf" });

    const finderRes = await ask({
      type: "ask",
      id: "2",
      method: "files.open",
      params: { path: "~/Documents/deck.pdf", how: "finder" },
    });
    expect(finderRes).toEqual({ path: "~/Documents/deck.pdf" });
    expect(opened.map((o) => o.how)).toEqual(["app", "finder"]);
  });

  it("still refuses files.open on macOS when mac_files is switched off", async () => {
    await writeFile(join(home, "Documents/deck.pdf"), "%PDF");
    const ask = makeAnswerer("darwin", []);

    await expect(
      ask({
        type: "ask",
        id: "1",
        method: "files.open",
        params: { path: "~/Documents/deck.pdf", how: "app" },
      }),
    ).rejects.toMatchObject({ code: "switched_off" });
  });

  it("refuses executables and scripts for how=app, while allowing how=finder", async () => {
    await writeFile(join(home, "Documents/setup.exe"), "MZ");
    await writeFile(join(home, "Documents/run.ps1"), "Write-Host hi");
    const script = join(home, "Documents/tool.sh");
    await writeFile(script, "#!/bin/sh\necho hi\n");
    await chmod(script, 0o755);

    const winAsk = makeAnswerer("win32", []);
    for (const p of ["~/Documents/setup.exe", "~/Documents/run.ps1"]) {
      await expect(
        winAsk({ type: "ask", id: "1", method: "files.open", params: { path: p, how: "app" } }),
      ).rejects.toBeInstanceOf(DeviceRefused);
    }

    const linuxAsk = makeAnswerer("linux", []);
    await expect(
      linuxAsk({
        type: "ask",
        id: "2",
        method: "files.open",
        params: { path: "~/Documents/tool.sh", how: "app" },
      }),
    ).rejects.toMatchObject({ code: "bad_request" });

    // Showing in file manager is allowed for scripts.
    await expect(
      linuxAsk({
        type: "ask",
        id: "3",
        method: "files.open",
        params: { path: "~/Documents/tool.sh", how: "finder" },
      }),
    ).resolves.toEqual({ path: "~/Documents/tool.sh" });
  });

  it("refuses off-limits secret paths", async () => {
    await writeFile(join(home, ".ssh/id_rsa"), "PRIVATE");
    await writeFile(join(home, "Documents/.env"), "KEY=1");
    const ask = makeAnswerer("linux", []);

    for (const secret of ["~/.ssh/id_rsa", "~/Documents/.env"]) {
      await expect(
        ask({ type: "ask", id: "1", method: "files.open", params: { path: secret, how: "app" } }),
      ).rejects.toMatchObject({ code: "off_limits" });
    }
    const winOffLimits = offLimitsOn(
      "D:\\Users\\dana",
      ["D:\\Users\\dana\\AppData\\Roaming\\Atlas"],
      "D:\\Users\\dana",
    );
    expect(isSecret("D:\\Users\\dana\\.ssh\\id_rsa")).toBe(true);
    expect(winOffLimits("D:\\Users\\dana\\Documents\\.env")).toBe(true);
    expect(winOffLimits("D:\\Users\\dana\\Documents\\plan.md")).toBe(false);
  });
});
