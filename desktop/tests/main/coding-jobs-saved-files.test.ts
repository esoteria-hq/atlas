// A coding job's screenshots and recordings on a computer whose window has no Files anywhere
// (Linux): its file cards read and open what the job saved in its repository's atlas-artifacts/,
// and nothing else in the home folder, the job's own record and a link the job made included.
import { mkdirSync, mkdtempSync, realpathSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it } from "vitest";
import { savedFiles } from "../../src/main/coding-jobs/saved-files";
import { ON_WINDOWS } from "./posix-only";

const JOB = "job-60b7b94cbb72b4fa0089db3f";
const SAVED = `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/heading.png`;
const PICTURE = Buffer.from("\x89PNG\r\n\x1a\nheading");

function computer() {
  const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-home-")));
  const opened: [string, "app" | "finder"][] = [];
  const put = (path: string, content: string | Buffer) => {
    const real = join(home, path.slice(2));
    mkdirSync(dirname(real), { recursive: true });
    writeFileSync(real, content);
    return real;
  };
  const files = savedFiles(home, async (real, how) => {
    opened.push([real, how]);
  });
  return { home, put, files, opened };
}

describe.skipIf(ON_WINDOWS)("a coding job's saved files on a computer with no Files", () => {
  it("shows, reads and opens a picture the job saved", async () => {
    const { put, files, opened } = computer();
    const real = put(SAVED, PICTURE);

    expect(await files.here(SAVED)).toEqual({
      path: SAVED,
      name: "heading.png",
      folder: `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts`,
      kind: "image",
      size: PICTURE.length,
    });
    const read = await files.read(SAVED);
    expect(read?.name).toBe("heading.png");
    expect(Buffer.from(read?.data ?? []).equals(PICTURE)).toBe(true);
    expect(await files.open(SAVED, "app")).toBe(true);
    expect(await files.open(SAVED, "finder")).toBe(true);
    expect(opened).toEqual([
      [real, "app"],
      [real, "finder"],
    ]);
  });

  it("reaches nothing else in the home folder or the job's folder", async () => {
    const { put, files, opened } = computer();
    const elsewhere = [
      "~/Documents/holiday.png",
      "~/.ssh/id_ed25519",
      `~/Atlas/coding-jobs/${JOB}/job.json`,
      `~/Atlas/coding-jobs/${JOB}/repo/index.html`,
      `~/Atlas/coding-jobs/${JOB}/repo/screenshots/heading.png`,
      `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/notes.txt`,
      `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/../../job.png`,
    ];
    for (const path of elsewhere) put(path, PICTURE);

    for (const path of [...elsewhere, `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/gone.png`]) {
      expect(await files.here(path)).toBeNull();
      expect(await files.read(path)).toBeNull();
      expect(await files.open(path, "app")).toBe(false);
    }
    expect(opened).toEqual([]);
  });

  it("follows no link the job made, to a file or for its folder", async () => {
    const { home, put, files } = computer();
    const key = put("~/.ssh/id_ed25519.png", "PRIVATE KEY");
    const artifacts = join(home, `Atlas/coding-jobs/${JOB}/repo/atlas-artifacts`);
    mkdirSync(artifacts, { recursive: true });
    symlinkSync(key, join(artifacts, "key.png"));
    const other = `Atlas/coding-jobs/job-0123456789abcdef/repo`;
    mkdirSync(join(home, other), { recursive: true });
    symlinkSync(join(home, ".ssh"), join(home, other, "atlas-artifacts"));

    for (const path of [
      `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/key.png`,
      `~/${other}/atlas-artifacts/id_ed25519.png`,
    ]) {
      expect(await files.here(path)).toBeNull();
      expect(await files.read(path)).toBeNull();
      expect(await files.open(path, "app")).toBe(false);
    }
  });
});
