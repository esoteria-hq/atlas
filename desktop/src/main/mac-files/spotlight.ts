// Spotlight and the file system's own flags on this Mac, for Files: mdfind over the folders switched
// on (the kinds Atlas reads, a window of content-change dates up to a size, or one exact size), mdls
// for the pages Spotlight counts, and stat's dataless flag for files macOS keeps only in iCloud; for
// chat, mdfind over the whole Mac with each hit's date, and mdutil for the drives Spotlight indexes.
// Each is a fixed program run with folders, dates, sizes and paths only as arguments.
import { execFile } from "node:child_process";
import { DeviceRefused } from "../device/asks";
import type { MacFileKind } from "../../contract/generated";
import type { AnywhereSpotlight, SpotlightHit } from "./anywhere";
import type { Spotlight } from "./files";
import { KINDS_READ } from "./filter";
import { wordsOf } from "./words";

export type ProgramRun = (
  program: string,
  args: readonly string[],
) => Promise<{ code: number; stdout: string; stderr: string }>;

/** A program itself, given its arguments; a big folder's listing can take a while. */
export const runProgram: ProgramRun = (program, args) =>
  new Promise((resolve) => {
    execFile(
      program,
      [...args],
      { timeout: 60_000, maxBuffer: 256 * 1024 * 1024, windowsHide: true },
      (error, stdout, stderr) => {
        const code = error ? (typeof error.code === "number" ? error.code : 1) : 0;
        resolve({ code, stdout, stderr: stderr || (error?.message ?? "") });
      },
    );
  });

/** When a file's contents last changed, to Spotlight. */
const CHANGED = "kMDItemFSContentChangeDate";
/** mdls and stat are given at most this many paths at a time. */
const PATHS_AT_ONCE = 100;
/** SF_DATALESS (sys/stat.h): the file's contents aren't on this Mac, and reading it fetches them. */
const DATALESS = 0x40000000;
const KINDS_QUERY = `(${[...KINDS_READ].map((kind) => `kMDItemFSName == "*${kind}"c`).join(" || ")})`;

export function spotlight(run: ProgramRun = runProgram): Spotlight {
  return {
    changed: (folders, since, before, mostBytes) =>
      find(run, folders, [
        ...(since === null ? [] : [changedOrAddedSince(since)]),
        ...(before === null ? [] : [`${CHANGED} < ${isoTime(Math.ceil(before))}`]),
        `kMDItemFSSize <= ${Math.floor(mostBytes)}`,
        KINDS_QUERY,
      ]),
    sized: (folders, size) => find(run, folders, [`kMDItemFSSize == ${size}`, KINDS_QUERY]),
    pages: async (paths) => {
      const pages = new Map<string, number>();
      for (const batch of batches(paths)) {
        const done = await run("/usr/bin/mdls", [
          "-name",
          "kMDItemNumberOfPages",
          "-raw",
          "-nullMarker",
          "",
          ...batch,
        ]);
        const counts = done.stdout.split("\0");
        // mdls stops at a file it can't find: then none of its answers can be matched up.
        if (done.code !== 0 || counts.length !== batch.length) continue;
        batch.forEach((path, n) => {
          const count = Number.parseInt(counts[n] ?? "", 10);
          if (Number.isInteger(count)) pages.set(path, count);
        });
      }
      return pages;
    },
  };
}

/** A file copied, moved, downloaded or unzipped keeps its contents' old date; the day it arrived in
 * its folder is `kMDItemDateAdded`. */
function changedOrAddedSince(since: number): string {
  const at = isoTime(Math.floor(since));
  return `(${CHANGED} >= ${at} || kMDItemDateAdded >= ${at})`;
}

/** Ask iCloud to bring a file kept only there down to this Mac (`brctl download`), then look each
 * second, for a minute at most: whether it is here now. */
export async function downloadFromICloud(
  real: string,
  run: ProgramRun = runProgram,
  wait: (ms: number) => Promise<void> = (ms) => new Promise((done) => setTimeout(done, ms)),
): Promise<boolean> {
  await run("/usr/bin/brctl", ["download", real]);
  for (let looked = 0; ; looked += 1) {
    if (!(await notDownloaded([real], run)).has(real)) return true;
    if (looked === DOWNLOAD_LOOKS) return false;
    await wait(1000);
  }
}

/** How many seconds a download from iCloud is waited for. */
const DOWNLOAD_LOOKS = 60;

/** Spotlight over the whole Mac for chat: every word of the rep's in a file's contents (a word
 * starting so) or its name, every word of `name` in its name, its kind, and when its contents
 * changed. The rep's words are only ever letters and digits inside quotes. Each hit comes with the
 * content-change date Spotlight holds (`-attr`), so the newest can be looked at first however many
 * match: mdfind itself answers in no order. */
export function anywhereSpotlight(run: ProgramRun = runProgram): AnywhereSpotlight {
  return {
    search: async ({ words, name, kind, changed_after, changed_before }, scopes) => {
      const query = [
        ...wordsOf(words).map(
          (word) => `(kMDItemTextContent == "${word}*"cdw || kMDItemFSName == "*${word}*"cd)`,
        ),
        ...wordsOf(name).map((word) => `kMDItemFSName == "*${word}*"cd`),
        ...(kind === null || kind === "other" ? [] : [contentTypes(kind)]),
        ...(changed_after === null ? [] : [`${CHANGED} >= ${isoTime(Math.floor(changed_after))}`]),
        ...(changed_before === null ? [] : [`${CHANGED} < ${isoTime(Math.ceil(changed_before))}`]),
      ];
      const where = scopes.flatMap((scope) => ["-onlyin", scope]);
      const asked = ["-0", "-attr", CHANGED, ...where, query.join(" && ")];
      const done = await run("/usr/bin/mdfind", asked);
      return done.code === 0 ? done.stdout.split("\0").filter(Boolean).map(hitOf) : null;
    },
    indexes: async (drive) =>
      (await run("/usr/bin/mdutil", ["-s", drive])).stdout.includes("Indexing enabled"),
  };
}

/** The content types (`kMDItemContentTypeTree` holds every type a file's conforms to) of each kind
 * `kinds.ts` names. CSV and TSV are spreadsheets there but delimited text to macOS. */
const CONTENT_TYPES: Record<Exclude<MacFileKind, "other">, readonly string[]> = {
  pdf: ["com.adobe.pdf"],
  presentation: ["public.presentation"],
  spreadsheet: ["public.spreadsheet", "public.delimited-values-text"],
  image: ["public.image"],
  text: ["public.text"],
  document: [
    "org.openxmlformats.wordprocessingml.document",
    "com.microsoft.word.doc",
    "com.apple.iwork.pages.pages",
    "com.apple.iwork.pages.sffpages",
    "public.rtf",
    "org.oasis-open.opendocument.text",
  ],
  folder: ["public.folder"],
};

function contentTypes(kind: Exclude<MacFileKind, "other">): string {
  const types = CONTENT_TYPES[kind].map((type) => `kMDItemContentTypeTree == "${type}"`);
  return `(${types.join(" || ")})`;
}

/** One record of `mdfind -attr`: the path, three spaces, then `name = value`; the value is
 * `(null)` when Spotlight holds none, else a time such as `2026-10-09 15:00:20 +0000`. */
function hitOf(record: string): SpotlightHit {
  const marker = `   ${CHANGED} = `;
  const cut = record.lastIndexOf(marker);
  if (cut < 0) return { path: record, changed: null };
  const time = /^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d) ([+-]\d\d)(\d\d)$/.exec(
    record.slice(cut + marker.length),
  );
  const ms = time ? Date.parse(`${time[1]}T${time[2]}${time[3]}:${time[4]}`) : Number.NaN;
  return { path: record.slice(0, cut), changed: Number.isNaN(ms) ? null : ms / 1000 };
}

/** Of `paths`, those macOS keeps only in iCloud, and any stat can't vouch for: a file is never
 * opened unless stat says its contents are on this Mac. */
export async function notDownloaded(
  paths: readonly string[],
  run: ProgramRun = runProgram,
): Promise<Set<string>> {
  const inICloud = new Set<string>();
  for (const batch of batches(paths)) {
    // stat leaves out a file it can't find, so a batch that doesn't add up is asked a file at a time.
    const flags =
      (await flagsOf(run, batch)) ??
      (await Promise.all(batch.map(async (path) => (await flagsOf(run, [path]))?.[0] ?? null)));
    batch.forEach((path, n) => {
      const flag = flags[n];
      if (flag === null || flag === undefined || (flag & DATALESS) !== 0) inICloud.add(path);
    });
  }
  return inICloud;
}

async function flagsOf(run: ProgramRun, paths: readonly string[]): Promise<number[] | null> {
  const done = await run("/usr/bin/stat", ["-f", "%Xf", ...paths]);
  const flags = done.stdout
    .split("\n")
    .filter(Boolean)
    .map((line) => Number.parseInt(line, 16));
  return done.code === 0 && flags.length === paths.length && !flags.some(Number.isNaN)
    ? flags
    : null;
}

async function find(
  run: ProgramRun,
  folders: readonly string[],
  query: string[],
): Promise<string[]> {
  if (folders.length === 0) return [];
  const where = folders.flatMap((folder) => ["-onlyin", folder]);
  const done = await run("/usr/bin/mdfind", ["-0", ...where, query.join(" && ")]);
  if (done.code !== 0) {
    throw new DeviceRefused(
      "failed",
      `Spotlight couldn't search this Mac: ${done.stderr.trim() || "it gave no reason"}`,
    );
  }
  return done.stdout.split("\0").filter(Boolean);
}

/** A time Spotlight's queries take, to the second. */
function isoTime(seconds: number): string {
  return `$time.iso(${new Date(seconds * 1000).toISOString().replace(/\.\d{3}Z$/, "Z")})`;
}

function batches(paths: readonly string[]): string[][] {
  const out: string[][] = [];
  for (let at = 0; at < paths.length; at += PATHS_AT_ONCE) {
    out.push(paths.slice(at, at + PATHS_AT_ONCE));
  }
  return out;
}
