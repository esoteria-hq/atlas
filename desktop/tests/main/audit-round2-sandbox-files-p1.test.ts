// Red-first tests for Round-2 Group 4 sandbox and mac-files P1s:
// P1.25 (macOS box denies symlinked secret targets; Linux box covers secrets on symlink alias),
// P1.26 (case-insensitive isWithin on macOS APFS).
import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { jobBoxProfile } from "../../src/main/coding-jobs/box";
import { linuxBoxArgs } from "../../src/main/coding-jobs/linux-box";
import { realLook } from "../../src/main/coding-jobs/look";
import { boxProfile } from "../../src/main/mac-commands/box";
import { isWithin } from "../../src/main/mac-files/anywhere";

const temps: string[] = [];
const makeTemp = () => {
  const dir = mkdtempSync(join(tmpdir(), "atlas-round2-g4-"));
  temps.push(dir);
  return dir;
};

afterEach(() => {
  for (const dir of temps.splice(0)) rmSync(dir, { recursive: true, force: true });
});

describe("P1.25: macOS and Linux sandboxes block symlinked secret targets", () => {
  it("macOS mac-commands and coding-jobs boxes deny realpath targets of symlinked ~/.ssh", () => {
    const root = realpathSync(makeTemp());
    const home = join(root, "home");
    const dotfilesSsh = join(root, "dotfiles", "my-ssh-vault");
    mkdirSync(home, { recursive: true });
    mkdirSync(dotfilesSsh, { recursive: true });
    writeFileSync(join(dotfilesSsh, "config"), "Host prod\n");
    symlinkSync(dotfilesSsh, join(home, ".ssh"));

    const cmdProfile = boxProfile({
      scratch: join(root, "scratch"),
      home,
      accountHome: home,
      atlasFolders: [join(home, ".atlas")],
    });
    const jobProfile = jobBoxProfile({
      folder: join(home, "Atlas", "coding-jobs", "job-0123456789abcdef01234567"),
      home,
      accountHome: home,
      atlasFolders: [join(home, ".atlas")],
      programs: [],
      temp: join(root, "tmp", "T"),
      ownTemp: join(root, "own-tmp"),
      agent: "atlas",
    });

    const caselessTag = "[mM][yY]-[sS][sS][hH]-[vV][aA][uU][lL][tT]";
    expect(cmdProfile).toContain(caselessTag);
    expect(jobProfile).toContain(caselessTag);
  });

  it.skipIf(process.platform === "win32")(
    "Linux coding-job box covers secrets under both real path and symlink alias mount",
    () => {
      const root = realpathSync(makeTemp());
      const home = join(root, "home");
      const realCache = join(root, "real-cache");
      const aliasCache = join(home, ".cache");
      mkdirSync(home, { recursive: true });
      mkdirSync(join(realCache, ".aws"), { recursive: true });
      symlinkSync(realCache, aliasCache);

      const args = linuxBoxArgs(
        {
          folder: join(home, "Atlas", "coding-jobs", "job-1"),
          home,
          accountHome: home,
          atlasFolders: [join(home, ".atlas")],
          programs: [],
          ownTemp: join(root, "own-tmp"),
          agent: "atlas",
          path: undefined,
        },
        realLook,
      );

      const tmpfsTargets = new Set<string>();
      for (let i = 0; i < args.length - 1; i++) {
        if (args[i] === "--tmpfs") {
          const next = args[i + 1];
          if (next) tmpfsTargets.add(next);
        }
      }
      expect(tmpfsTargets.has(join(realCache, ".aws"))).toBe(true);
      expect(tmpfsTargets.has(join(aliasCache, ".aws"))).toBe(true);
    },
  );
});

describe("P1.26: mac-files isWithin compares paths case-insensitively for macOS APFS", () => {
  it("recognizes lowercase desktop and vault subpaths as within capitalized folders", () => {
    expect(isWithin("/Users/dana/desktop/notes.txt", "/Users/dana/Desktop")).toBe(true);
    expect(isWithin("/Users/dana/obsidian/MyVault/Note.md", "/Users/dana/Obsidian/myvault")).toBe(
      true,
    );
    expect(isWithin("/Users/dana/library/Caches/app", "/Users/dana/Library")).toBe(true);
    expect(isWithin("/Users/dana/DesktopOther/file.txt", "/Users/dana/Desktop")).toBe(false);
  });
});
