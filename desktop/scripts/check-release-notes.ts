// The release notes check: the notes of the desktop version in package.json
// (`desktop/release-notes/<version>.json`) are notes the app can show, by the app's own rules
// (`src/shared/release-notes.ts`), so a version bump learns of missing or wrong notes on its pull
// request, long before its release builds.
//   bun scripts/check-release-notes.ts            (desktop-static) the version's notes, if any, are
//                                                 right; a version bumped since main has them
//   bun scripts/check-release-notes.ts --release  (the release, and its package step) the
//                                                 version's notes are there and right
/* global console, process */
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { isRecord, readJson } from "../src/shared/narrow";
import { checkReleaseNotes } from "../src/shared/release-notes";

const DESKTOP = join(import.meta.dirname, "..");
const EMPTY = '{"new": [], "fixed": [], "more_fixes": 0}';

function howToWrite(version: string): string {
  return (
    `Write it with \`uv run --script scripts/release_notes.py ${version}\`, review it and commit ` +
    `it. For an urgent fix with no time for notes, commit it as ${EMPTY}: the release then goes ` +
    "out without a What's new link."
  );
}

/** What is wrong with `version`'s notes file, or null when it may ship. `text` is the file's, or
 * null when there is none; `required`, the version was bumped or a release builds it. */
export function notesProblem({
  version,
  text,
  required,
}: {
  version: string;
  text: string | null;
  required: boolean;
}): string | null {
  const file = `desktop/release-notes/${version}.json`;
  if (text === null)
    return required
      ? `Atlas ${version} has no notes: ${file} is missing. ${howToWrite(version)}`
      : null;
  const value = readJson(text);
  if (value === undefined) return `${file} isn't JSON. ${howToWrite(version)}`;
  const checked = checkReleaseNotes(value);
  return checked.kind === "wrong"
    ? `${file} isn't notes the app can show: it needs ${checked.problem}. ${howToWrite(version)}`
    : null;
}

function git(...args: string[]): string | null {
  try {
    const out = execFileSync("git", args, {
      cwd: DESKTOP,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    });
    return out.trim() || null;
  } catch {
    return null;
  }
}

function versionIn(packageJson: string | null): string | null {
  const read = packageJson === null ? undefined : readJson(packageJson);
  return isRecord(read) && typeof read.version === "string" ? read.version : null;
}

/** The desktop's version where this branch left main (CI's pull request checkout, fetched two
 * deep, has the merge's first parent), or null with no base to compare with. */
function baseVersion(): string | null {
  const base =
    git("merge-base", "origin/main", "HEAD") ?? git("rev-parse", "--verify", "-q", "HEAD^1");
  return base && versionIn(git("show", `${base}:desktop/package.json`));
}

function main(): number {
  const version = versionIn(readFileSync(join(DESKTOP, "package.json"), "utf8"));
  if (!version) {
    console.log("desktop/package.json has no version.");
    return 1;
  }
  const release = process.argv.includes("--release");
  const was = release ? null : baseVersion();
  const required = release || (was !== null && was !== version);
  const path = join(DESKTOP, "release-notes", `${version}.json`);
  const text = existsSync(path) ? readFileSync(path, "utf8") : null;
  const problem = notesProblem({ version, text, required });
  if (problem) {
    console.log(problem);
    return 1;
  }
  console.log(
    text === null
      ? `Atlas ${version} is main's version, so it needs no new notes.`
      : `desktop/release-notes/${version}.json: notes the app can show.`,
  );
  return 0;
}

if (resolve(process.argv[1] ?? "") === fileURLToPath(import.meta.url)) process.exit(main());
