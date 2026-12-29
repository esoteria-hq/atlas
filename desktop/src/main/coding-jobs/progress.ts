// How far a coding job on this Mac got, as the cloud computer reads it
// (cloud_computer/cloud_computer/coding_receipts.py): its change counts and its saved artifacts.
// git
// reads the repository inside the job's box: a hook or filter the job put there runs with the
// reader.
import { existsSync, lstatSync, readdirSync } from "node:fs";
import { extname, join } from "node:path";
import type {
  CodingArtifactOnTheMac,
  CodingChangesOnTheMac,
  CodingCommit,
  CodingDiffFile,
  CodingJobOnTheMac,
} from "../../contract/generated";
import { quoted } from "./program-types";

/** Runs git with these arguments on the job's repository, in the job's box. */
export type GitRead = (gitArgs: string) => Promise<{ code: number | null; output: string }>;
// No hook, no file system monitor and no signature check, whatever the repository's settings say.
const READ_ONLY = "-c core.hooksPath=/dev/null -c core.fsmonitor=false -c log.showSignature=false";

export const ARTIFACTS = "atlas-artifacts";
/** git's own name for a tree with nothing in it, which a repository with no commit yet started at. */
export const EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904";
const MOST_ARTIFACTS = 12;
const MAX_PATCH_CHARS = 120_000;
const MOST_DIFF = 20_000;
export const MOST_BYTES = { image: 25_000_000, video: 15_000_000 } as const;
export const IMAGES = new Set([".png", ".jpg", ".jpeg", ".gif", ".webp"]);
export const VIDEOS = new Set([".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi"]);

/** How far the job got: its change counts against `start` and the screenshots and recordings it
 * saved (those `named` names once a turn ended, every one so far while it works). */
export async function progressIn(
  read: GitRead,
  repository: string,
  start: string | null,
  named: readonly string[] | null,
  shown: (path: string) => string,
): Promise<Pick<CodingJobOnTheMac, "changes" | "artifacts">> {
  if (!existsSync(join(repository, ".git"))) return { changes: null, artifacts: [] };
  const diffed = await read(
    `${READ_ONLY} diff --numstat --no-ext-diff --no-textconv ${quoted(start ?? EMPTY_TREE)}`,
  );
  return {
    changes: diffed.code === 0 ? counted(diffed.output) : null,
    artifacts: savedArtifacts(repository, named, shown),
  };
}

/** Changed files and bounded unified diff against `start`, read inside the job's box. */
export async function diffIn(
  read: GitRead,
  repository: string,
  start: string | null,
): Promise<{ files: CodingDiffFile[]; patch: string; truncated: boolean }> {
  if (!existsSync(join(repository, ".git"))) return { files: [], patch: "", truncated: false };
  const since = quoted(start ?? EMPTY_TREE);
  const statRun = await read(`${READ_ONLY} diff --numstat --no-ext-diff --no-textconv ${since}`);
  if (statRun.code !== 0) return { files: [], patch: "", truncated: false };
  const files = diffFiles(statRun.output);
  if (files.length === 0) return { files: [], patch: "", truncated: false };
  const patchRun = await read(`${READ_ONLY} diff --no-ext-diff --no-textconv ${since}`);
  const raw = patchRun.code === 0 ? patchRun.output : "";
  const truncated = raw.length > MAX_PATCH_CHARS;
  return { files, patch: truncated ? raw.slice(0, MAX_PATCH_CHARS) : raw, truncated };
}

/** Unified git diff since `start`, bounded to `MOST_DIFF`, or null when empty or unavailable. */
export async function transcriptDiffIn(
  read: GitRead,
  repository: string,
  start: string | null,
): Promise<string | null> {
  if (!existsSync(join(repository, ".git"))) return null;
  const diffed = await read(
    `${READ_ONLY} diff --no-ext-diff --no-textconv ${quoted(start ?? EMPTY_TREE)}`,
  );
  if (diffed.code !== 0 || !diffed.output.trim()) return null;
  return diffed.output.slice(0, MOST_DIFF);
}

export function diffFiles(numstat: string): CodingDiffFile[] {
  return numstat
    .split("\n")
    .map((line) => /^(\d+|-)\t(\d+|-)\t(.+)$/.exec(line))
    .filter((row) => row !== null)
    .map((row) => {
      const addedRaw = row[1] ?? "0";
      const removedRaw = row[2] ?? "0";
      const binary = addedRaw === "-" || removedRaw === "-";
      return {
        path: row[3] ?? "",
        added: binary ? 0 : Number(addedRaw),
        removed: binary ? 0 : Number(removedRaw),
        binary,
      };
    });
}

/** `named`, then each file in the repository's `atlas-artifacts/` a turn's `summary` names that
 * `named` doesn't yet. */
export function namedIn(repository: string, summary: string, named: readonly string[]): string[] {
  const folder = join(repository, ARTIFACTS);
  if (!lstatOrNull(folder)?.isDirectory()) return [...named];
  const added = readdirSync(folder).filter((name) => !named.includes(name) && names(summary, name));
  return [...named, ...added];
}

// The cloud computer's twin uses Python's `\w`: letters, numbers and `_`.
const NAME_GOES_ON_BEFORE = /[\p{L}\p{N}_./-]$/u;
const NAME_GOES_ON_AFTER = /^(?:[\p{L}\p{N}_/-]|\.[\p{L}\p{N}_-])/u;

/** Whether `summary` names the file `name` whole: bare, or at the end of a path into
 * `atlas-artifacts/`, never inside a longer name (`banana.png`, `a.png.bak`) or another folder's
 * path. A sentence's last full stop ends a name. The cloud computer matches the same way
 * (cloud_computer/coding_pictures.py): both pass cloud_computer/tests/picture_names.json. */
function names(summary: string, name: string): boolean {
  for (let at = summary.indexOf(name); at !== -1; at = summary.indexOf(name, at + 1)) {
    const before = summary.slice(0, at);
    const after = summary.slice(at + name.length);
    const starts =
      before === "" || before.endsWith(`${ARTIFACTS}/`) || !NAME_GOES_ON_BEFORE.test(before);
    if (starts && !NAME_GOES_ON_AFTER.test(after)) return true;
  }
  return false;
}

/** The commits in `range` (the Work branch's since the job started), oldest first. */
export async function commitsIn(read: GitRead, range: string): Promise<CodingCommit[]> {
  const logged = await read(`${READ_ONLY} log --reverse --format=%H%x09%s ${quoted(range)} --`);
  if (logged.code !== 0) return [];
  return logged.output
    .split("\n")
    .filter((line) => /^[0-9a-f]{40,64}\t/.test(line))
    .map((line) => {
      const [sha = "", ...subject] = line.split("\t");
      return { sha, subject: subject.join("\t") };
    });
}

/** Lines added and removed and files changed, from `git diff --numstat` (a binary file counts as
 * changed, with no lines). */
export function counted(numstat: string): CodingChangesOnTheMac {
  const rows = numstat
    .split("\n")
    .map((line) => /^(\d+|-)\t(\d+|-)\t.+$/.exec(line))
    .filter((row) => row !== null);
  const lines = (value: string | undefined) => (value && value !== "-" ? Number(value) : 0);
  return {
    added: rows.reduce((sum, row) => sum + lines(row[1]), 0),
    removed: rows.reduce((sum, row) => sum + lines(row[2]), 0),
    files: rows.length,
  };
}

/** The screenshots and recordings in the repository's `atlas-artifacts/`, each within the
 * limit for an attachment: those `named` names, or every one saved so far (`named` null), in the
 * order they were saved (then by name), the newest `MOST_ARTIFACTS` of them; `shown` gives a path
 * as the user sees it (`~/…`). */
export function savedArtifacts(
  repository: string,
  named: readonly string[] | null,
  shown: (path: string) => string,
): CodingArtifactOnTheMac[] {
  const folder = join(repository, ARTIFACTS);
  const found = lstatOrNull(folder);
  if (!found?.isDirectory()) return [];
  const saved: { name: string; at: number; artifact: CodingArtifactOnTheMac }[] = [];
  for (const name of named ?? readdirSync(folder)) {
    const suffix = extname(name).toLowerCase();
    const kind = IMAGES.has(suffix) ? "image" : VIDEOS.has(suffix) ? "video" : null;
    const file = lstatOrNull(join(folder, name));
    if (kind === null || !file?.isFile()) continue;
    if (file.size > MOST_BYTES[kind]) continue;
    const artifact: CodingArtifactOnTheMac = {
      path: shown(join(folder, name)),
      kind,
      bytes: file.size,
    };
    saved.push({ name, at: file.mtimeMs, artifact });
  }
  return saved
    .sort((one, other) => one.at - other.at || (one.name < other.name ? -1 : 1))
    .slice(-MOST_ARTIFACTS)
    .map((each) => each.artifact);
}

function lstatOrNull(path: string) {
  try {
    return lstatSync(path);
  } catch {
    return null;
  }
}
