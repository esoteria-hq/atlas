// Atlas updates itself on Linux only when it runs from its own AppImage.
import { spawn } from "node:child_process";
import { chmodSync, existsSync, mkdtempSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import { installAppImage, ownAppImage, reopenAppImage } from "../../src/main/appimage";

const APPIMAGE_TS = join(import.meta.dirname, "../../src/main/appimage.ts");

function standIn(): { folder: string; image: string; started: string } {
  const folder = mkdtempSync(join(tmpdir(), "atlas-reopen-"));
  const started = join(folder, "started");
  const image = join(folder, "Atlas.AppImage");
  writeFileSync(image, `#!/bin/sh\necho "$@" > ${started}.tmp && mv ${started}.tmp ${started}\n`);
  chmodSync(image, 0o755);
  return { folder, image, started };
}

const startedWith = async (started: string) => {
  await vi.waitFor(() => expect(existsSync(started)).toBe(true), { timeout: 3000 });
  return readFileSync(started, "utf8");
};

function runningAtlas(): { pid: number; end: () => Promise<void> } {
  const atlas = spawn("sleep", ["infinity"]);
  const ended = new Promise<void>((resolve) => atlas.once("exit", () => resolve()));
  const end = () => {
    atlas.kill();
    return ended;
  };
  onTestFinished(end);
  return { pid: atlas.pid ?? 0, end };
}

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

describe.skipIf(process.platform !== "linux")("reopening Atlas from its own AppImage", () => {
  it("starts the AppImage with Atlas's arguments once this Atlas has ended", async () => {
    const { image, started } = standIn();
    const atlas = runningAtlas();
    const env = { APPIMAGE: image, APPDIR: dirname(process.execPath) };

    expect(reopenAppImage(env, process.execPath, ["--no-sandbox", "--x"], atlas.pid)).toBe(true);

    await new Promise((resolve) => setTimeout(resolve, 200));
    expect(existsSync(started)).toBe(false);
    await atlas.end();
    await vi.waitFor(() => expect(readFileSync(started, "utf8")).toBe("--no-sandbox --x\n"), {
      timeout: 3000,
    });
  });

  it("does nothing when Atlas doesn't run from its own AppImage", () => {
    expect(reopenAppImage({}, "/opt/Atlas/Atlas", [], process.pid)).toBe(false);
  });

  // Node's children inherit every descriptor not marked close-on-exec (Bun's don't).
  it("starts the AppImage holding none of the descriptors this Atlas had open", async () => {
    const { folder, image } = standIn();
    const held = join(folder, "held");
    const marker = join(folder, "atlas-had-this-open");
    writeFileSync(marker, "");
    writeFileSync(
      image,
      `#!/bin/sh\nfor fd in /proc/$$/fd/*; do readlink "$fd"; done > ${held}.tmp; mv ${held}.tmp ${held}\n`,
    );
    const env = JSON.stringify({ APPIMAGE: image, APPDIR: "/" });
    const atlas = [
      `const { reopenAppImage } = await import(${JSON.stringify(APPIMAGE_TS)});`,
      `reopenAppImage(${env}, process.execPath, [], process.pid);`,
    ].join(" ");
    spawn("bash", ["-c", 'exec 44<"$0"; exec node --input-type=module -e "$1"', marker, atlas], {
      stdio: "ignore",
    });

    await vi.waitFor(() => expect(existsSync(held)).toBe(true), { timeout: 3000 });
    expect(readFileSync(held, "utf8").split("\n")).not.toContain(marker);
  });

  // A container started with `sleep infinity` reaps nothing, so an Atlas that ended stays a zombie.
  it("starts the AppImage once this Atlas has ended, though nothing reaps it", async () => {
    const { image, started } = standIn();
    const holdZombie = `
import os
import sys
pid = os.fork()
if pid == 0:
    os._exit(0)
os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
print(pid, flush=True)
sys.stdin.read()
os.waitpid(pid, 0)
`;
    const reaper = spawn("python3", ["-c", holdZombie], {
      stdio: ["pipe", "pipe", "inherit"],
    });
    const reaped = new Promise((resolve) => reaper.once("exit", resolve));
    try {
      const pid = Number(
        await new Promise<string>((resolve) =>
          reaper.stdout.once("data", (line) => resolve(`${line}`)),
        ),
      );
      expect(readFileSync(`/proc/${pid}/stat`, "utf8").split(") ")[1]?.[0]).toBe("Z");

      reopenAppImage({ APPIMAGE: image, APPDIR: "/" }, process.execPath, ["--x"], pid);

      expect(await startedWith(started)).toBe("--x\n");
    } finally {
      reaper.stdin.end();
      await reaped;
    }
  });
});

// An AppImage is Linux's, its stand-in here a shell script with POSIX's modes, which Windows has
// neither of; the Mac runs these too.
describe.skipIf(process.platform === "win32")(
  "installing an update to Atlas's own AppImage",
  () => {
    // Waiting for this Atlas to end reads /proc, which only Linux has.
    it.skipIf(process.platform !== "linux")(
      "puts the update in its place and starts it, with no arguments, once this Atlas has ended",
      async () => {
        const { folder, image, started } = standIn();
        const update = join(folder, "Atlas-0.1.11.AppImage");
        writeFileSync(update, readFileSync(image));
        chmodSync(update, 0o755);
        writeFileSync(image, "the old copy");
        const atlas = runningAtlas();
        const env = { APPIMAGE: image, APPDIR: "/" };

        expect(installAppImage(update, env, process.execPath, atlas.pid, true)).toBe(true);

        expect(readFileSync(image, "utf8")).toContain("echo");
        expect(existsSync(update)).toBe(false);
        await new Promise((resolve) => setTimeout(resolve, 200));
        expect(existsSync(started)).toBe(false);
        await atlas.end();
        expect(await startedWith(started)).toBe("\n");
      },
    );

    // An ordinary Quit installs a ready update and stays closed; electron-updater ran the new copy
    // from Atlas instead and waited for it to end.
    it("starts nothing when not to relaunch", async () => {
      const { folder, image, started } = standIn();
      const update = join(folder, "Atlas-0.1.11.AppImage");
      writeFileSync(update, readFileSync(image));
      chmodSync(update, 0o755);
      const atlas = spawn("sleep", ["0.1"]);
      const ended = new Promise((resolve) => atlas.on("exit", resolve));

      expect(
        installAppImage(
          update,
          { APPIMAGE: image, APPDIR: "/" },
          process.execPath,
          atlas.pid ?? 0,
          false,
        ),
      ).toBe(true);
      await ended;
      await new Promise((resolve) => setTimeout(resolve, 1000));

      expect(existsSync(started)).toBe(false);
      expect(existsSync(update)).toBe(false);
    });

    it("puts a download that can't run yet in place ready to run", () => {
      const { folder, image } = standIn();
      const update = join(folder, "Atlas-0.1.11.AppImage");
      writeFileSync(update, "the new copy");
      chmodSync(update, 0o644);

      expect(
        installAppImage(update, { APPIMAGE: image, APPDIR: "/" }, process.execPath, 0, false),
      ).toBe(true);

      expect(readFileSync(image, "utf8")).toBe("the new copy");
      expect(statSync(image).mode & 0o111).toBe(0o111);
    });

    it("keeps Atlas's own AppImage and the cached download when the target folder is not writable", () => {
      const { folder, image } = standIn();
      const cache = mkdtempSync(join(tmpdir(), "atlas-cache-"));
      const update = join(cache, "Atlas-0.1.11.AppImage");
      writeFileSync(update, "the new copy");
      chmodSync(folder, 0o555);
      try {
        expect(() =>
          installAppImage(update, { APPIMAGE: image, APPDIR: "/" }, process.execPath, 0, false),
        ).toThrow();
        expect(existsSync(update)).toBe(true);
        expect(readFileSync(image, "utf8")).toContain("echo");
      } finally {
        chmodSync(folder, 0o755);
      }

      expect(
        installAppImage(update, { APPIMAGE: image, APPDIR: "/" }, process.execPath, 0, false),
      ).toBe(true);
      expect(readFileSync(image, "utf8")).toBe("the new copy");
      expect(existsSync(update)).toBe(false);
    });

    it("keeps Atlas's own AppImage when the new one can't be put in place", () => {
      const { folder, image } = standIn();
      const missing = join(folder, "gone", "Atlas-0.1.11.AppImage");

      expect(() =>
        installAppImage(missing, { APPIMAGE: image, APPDIR: "/" }, process.execPath, 0, false),
      ).toThrow();

      expect(readFileSync(image, "utf8")).toContain("echo");
    });

    it("installs nothing when Atlas doesn't run from its own AppImage", () => {
      const { folder, image } = standIn();
      const update = join(folder, "Atlas-0.1.11.AppImage");
      writeFileSync(update, "the new copy");

      expect(installAppImage(update, {}, "/opt/Atlas/Atlas", process.pid, true)).toBe(false);
      expect(readFileSync(image, "utf8")).toContain("echo");
    });
  },
);
