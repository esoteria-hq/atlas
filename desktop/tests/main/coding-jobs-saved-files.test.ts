// A coding job's screenshots and recordings on a computer whose window has no Files anywhere
// (Linux): its file cards, and the engine's ask for the website's (`coding.artifact`), read and
// open what the job saved in its repository's atlas-artifacts/, and nothing else in the home
// folder, the job's own record and a link the job made included.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  closeSync,
  constants,
  mkdirSync,
  mkdtempSync,
  openSync,
  readFileSync,
  realpathSync,
  symlinkSync,
  truncateSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it } from "vitest";
import { savedFiles } from "../../src/main/coding-jobs/saved-files";
import { ON_WINDOWS } from "./posix-only";

const JOB = "job-60b7b94cbb72b4fa0089db3f";
const SAVED = `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/heading.png`;
const PICTURE = Buffer.from("\x89PNG\r\n\x1a\nheading");
const FIRST = { fingerprint: null, offset: 0 };
const NOT_FOUND = { code: "not_found", message: expect.not.stringMatching(/Mac/) };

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

/** Lets go of every open of `pipe` still waiting for a writer, so a failing test ends. */
function letGo(pipe: string) {
  for (let tries = 0; tries < 8; tries += 1) {
    try {
      closeSync(openSync(pipe, constants.O_WRONLY | constants.O_NONBLOCK));
    } catch {
      return;
    }
  }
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

  it("answers the engine's ask for a picture the job saved, a chunk at a time", async () => {
    const { put, files } = computer();
    const big = Buffer.concat([PICTURE, Buffer.alloc(1_500_000, 7)]);
    put(SAVED, big);
    const fingerprint = createHash("sha256").update(big).digest("hex");

    const first = await files.chunk({ path: SAVED, ...FIRST });
    const second = await files.chunk({ path: SAVED, fingerprint, offset: 1_048_576 });

    expect(first).toMatchObject({ path: SAVED, size: big.length, end: false, fingerprint });
    expect(second).toMatchObject({ path: SAVED, size: big.length, end: true, fingerprint });
    const read = Buffer.concat(
      [first.data, second.data].map((data) => Buffer.from(data, "base64")),
    );
    expect(read.equals(big)).toBe(true);
  });

  it.runIf(process.platform === "linux")(
    "reads a picture sent a chunk at a time through about once",
    async () => {
      const { put, files } = computer();
      const big = Buffer.alloc(4 * 1_048_576, 7);
      put(SAVED, big);
      const readSoFar = () =>
        Number(/^rchar: (\d+)$/m.exec(readFileSync("/proc/self/io", "utf8"))?.[1]);

      const before = readSoFar();
      let fingerprint: string | null = null;
      for (let offset = 0; offset < big.length; offset += 1_048_576)
        ({ fingerprint } = await files.chunk({ path: SAVED, fingerprint, offset }));
      const read = readSoFar() - before;

      expect(read / big.length).toBeLessThan(2.5);
    },
  );

  it("refuses plainly a picture or a recording bigger than a job's may be", async () => {
    const { home, files } = computer();
    const artifacts = join(home, `Atlas/coding-jobs/${JOB}/repo/atlas-artifacts`);
    mkdirSync(artifacts, { recursive: true });
    for (const [name, bytes] of [
      ["huge.png", 25_000_001],
      ["long.mp4", 15_000_001],
    ] as const) {
      writeFileSync(join(artifacts, name), "");
      truncateSync(join(artifacts, name), bytes);
      const path = `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/${name}`;

      await expect(files.chunk({ path, ...FIRST })).rejects.toMatchObject({
        code: "bad_request",
        message: expect.stringContaining(`${name} is bigger than`),
      });
    }
  });

  it("refuses a later chunk of a picture changed since the first", async () => {
    const { put, files } = computer();
    put(SAVED, PICTURE);
    const { fingerprint } = await files.chunk({ path: SAVED, ...FIRST });
    put(SAVED, Buffer.concat([PICTURE, PICTURE]));

    await expect(files.chunk({ path: SAVED, fingerprint, offset: 0 })).rejects.toMatchObject({
      code: "changed",
    });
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
      await expect(files.chunk({ path, ...FIRST })).rejects.toMatchObject(NOT_FOUND);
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
      await expect(files.chunk({ path, ...FIRST })).rejects.toMatchObject(NOT_FOUND);
    }
  });

  it("refuses a named pipe the job saved as a picture at once, never waiting on it", async () => {
    const { home, files } = computer();
    const artifacts = join(home, `Atlas/coding-jobs/${JOB}/repo/atlas-artifacts`);
    mkdirSync(artifacts, { recursive: true });
    const pipe = join(artifacts, "x.png");
    execFileSync("mkfifo", [pipe]);
    const path = `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/x.png`;

    try {
      const answered = await Promise.race([
        Promise.all([
          files.here(path),
          files.read(path),
          files.open(path, "app"),
          files.chunk({ path, ...FIRST }).catch((error: unknown) => error),
        ]),
        new Promise((resolve) => setTimeout(() => resolve("still waiting after 2s"), 2_000)),
      ]);

      expect(answered).toEqual([null, null, false, expect.objectContaining(NOT_FOUND)]);
    } finally {
      letGo(pipe);
    }
  });
});
