// A downloaded update's own release identity, read from inside its package (a Mac's ZIP, a Linux
// AppImage), must name the release that was checked; one in another shape is a package that
// differs, and isn't installed.
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";

const unzip = vi.hoisted(() => ({ prints: "", ran: [] as { file: string; args: string[] }[] }));

// An AppImage's --appimage-extract writes the one file it is asked for under squashfs-root, in the
// folder it runs in; unzip -p prints it.
vi.mock("node:child_process", () => ({
  execFile: (
    file: string,
    args: string[],
    options: { cwd?: string },
    done: (error: Error | null, result: { stdout: string }) => void,
  ) => {
    unzip.ran.push({ file, args });
    if (args[0] === "--appimage-extract" && options.cwd) {
      const resources = join(options.cwd, "squashfs-root", "resources");
      mkdirSync(resources, { recursive: true });
      writeFileSync(join(resources, "atlas-release.json"), unzip.prints);
      done(null, { stdout: "" });
    } else done(null, { stdout: unzip.prints });
  },
}));

const { verifyPackageIdentity } = await import("../../src/main/update-identity");

const TARGET = { version: "0.5.0", commit: "a".repeat(40), available: true };
const verify = (prints: string) => {
  unzip.prints = prints;
  return verifyPackageIdentity("darwin", "/tmp/Atlas.zip", TARGET);
};

describe("a downloaded Mac package's identity", () => {
  it("passes when it names the checked release", async () => {
    await expect(
      verify(JSON.stringify({ version: "0.5.0", commit: TARGET.commit })),
    ).resolves.toBeUndefined();
  });

  it.each([
    ["another release", JSON.stringify({ version: "0.4.0", commit: TARGET.commit })],
    ["null", "null"],
    ["a list", JSON.stringify(["0.5.0", TARGET.commit])],
    ["a version that isn't text", JSON.stringify({ version: 5, commit: TARGET.commit })],
    ["not JSON", "caution: filename not matched"],
  ])("is a package that differs: %s", async (_, prints) => {
    await expect(verify(prints)).rejects.toThrow("The downloaded package identity differs");
  });
});

describe("a downloaded Linux AppImage's identity", () => {
  const image = join(mkdtempSync(join(tmpdir(), "atlas-image-")), "Atlas.AppImage");
  writeFileSync(image, "an AppImage");
  const verifyImage = (prints: string) => {
    unzip.prints = prints;
    unzip.ran = [];
    return verifyPackageIdentity("linux", image, TARGET);
  };

  it("passes when the stamp it carries names the checked release, read without opening the app", async () => {
    await expect(
      verifyImage(JSON.stringify({ version: "0.5.0", commit: TARGET.commit })),
    ).resolves.toBeUndefined();
    expect(unzip.ran).toEqual([
      { file: image, args: ["--appimage-extract", "resources/atlas-release.json"] },
    ]);
  });

  it.each([
    ["another release", JSON.stringify({ version: "0.5.0", commit: "b".repeat(40) })],
    ["not JSON", "squashfs: no such file"],
  ])("is a package that differs: %s", async (_, prints) => {
    await expect(verifyImage(prints)).rejects.toThrow("The downloaded package identity differs");
  });
});
