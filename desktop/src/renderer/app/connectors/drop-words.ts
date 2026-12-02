// The files a rep hands Atlas, in words (old Atlas apps/desktop/src/renderer/views/atlas/
// ConnectorsScreen.tsx `takeFile`, `fmtSize`, `DROPS`; ConnectorsPanelsDrops.tsx `csvImportLine`,
// `linkedinStatusLine`; lib/linkedin-file.ts `linkedinImportLine`; old Atlas ADR-1174, ADR-1766):
// which file a box takes and why it refused one, and what Atlas will read from it. None is a
// connection: each hands Atlas one file, once.
import type { CsvRead, LinkedInFile, LinkedInRead } from "../../api/connectors";

/** What each box takes: its file's name or type, how large, and what to drop instead. */
export const DROPS = {
  // The most the engine keeps of one CSV (atlas/store/rolodex_uploads.py `MOST_BYTES`).
  csv: {
    ext: /\.(csv|tsv)$/i,
    type: /csv|tab-separated/,
    max: 5 * 1048576,
    what: "a CSV. Drop a .csv file here",
  },
  // LinkedIn's own download (the zip, or the Connections.csv inside it).
  linkedIn: {
    ext: /\.(zip|csv)$/i,
    type: /zip|csv/,
    max: 50 * 1048576,
    what: "LinkedIn's download. Drop the .zip LinkedIn sent you here",
  },
} as const;

export type DropKind = keyof typeof DROPS;

/** Where the rep asks LinkedIn for the file. */
export const LINKEDIN_EXPORT_URL = "https://www.linkedin.com/mypreferences/d/download-my-data";

/** "980 bytes", "12 KB", "1.5 MB". */
export function sizeOf(n: number): string {
  if (n < 1024) return `${n} bytes`;
  if (n < 1048576) return `${Math.round(n / 1024)} KB`;
  return `${(n / 1048576).toFixed(1).replace(/\.0$/, "")} MB`;
}

/** One file, of the box's type, not empty, and no larger than Atlas reads there: the file, or the
 * sentence that refused it. */
export function takeFile(kind: DropKind, files: ArrayLike<File> | null | undefined): File | string {
  const d = DROPS[kind];
  if (!files || files.length === 0) return "Nothing was dropped.";
  if (files.length > 1) return "One file at a time.";
  const f = files[0];
  if (!f) return "Nothing was dropped.";
  if (!d.ext.test(f.name) && !d.type.test(f.type)) return `${f.name} isn't ${d.what}.`;
  if (f.size === 0) return `${f.name} is empty.`;
  if (f.size > d.max)
    return `${f.name} is ${sizeOf(f.size)}; Atlas reads up to ${sizeOf(d.max)} here.`;
  return f;
}

/** "1,240". */
export const count = (n: number) => n.toLocaleString("en-US");

const counted = (n: number, one: string, many: string) => `${count(n)} ${n === 1 ? one : many}`;

/** Whether a CSV held any rows to read. */
export const csvLanded = (r: CsvRead) => r.rows > 0;

/** "Atlas is reading 240 rows into your Rolodex: they'll show on its pages once read." */
export function csvLine(r: CsvRead): string {
  if (r.rows === 0) return "It has no rows under its header.";
  return `Atlas is reading ${counted(r.rows, "row", "rows")} into your Rolodex: they'll show on its pages once read.`;
}

/** Whether a LinkedIn file held any connections. */
export const linkedInLanded = (r: LinkedInRead) => r.connections > 0;

/** "Atlas is reading 1,240 connections into your Rolodex: ..." */
export function linkedInLine(r: LinkedInRead): string {
  if (r.connections === 0) return "It has no connections in it.";
  return `Atlas is reading ${counted(r.connections, "connection", "connections")} into your Rolodex: they'll show on its pages once read, and a newer file shows who moved.`;
}

/** "Last file: 27 Sep 2026 · 1,240 connections.", or that there is none yet. */
export function linkedInStatus(f: LinkedInFile): string {
  if (!f.at) return "No file yet.";
  const day = new Date(f.at).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
  return `Last file: ${day} · ${counted(f.connections, "connection", "connections")}${
    f.stale ? ". It is over three months old; a fresh one shows who changed jobs." : "."
  }`;
}
