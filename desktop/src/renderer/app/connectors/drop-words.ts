// The files a user hands Atlas, in words: which file a box takes, why it refused one, what Atlas
// read.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsScreen.tsx `takeFile` and
// `DROPS`.
import { ROLODEX_FILE_MOST_BYTES } from "../../../contract/generated";
import type { CsvRead, LinkedInFile, LinkedInRead } from "../../api/connectors";
import { dayOf, type Zone } from "../../lib/day-clock";

export const DROPS = {
  csv: {
    ext: /\.(csv|tsv)$/i,
    type: /csv|tab-separated/,
    max: ROLODEX_FILE_MOST_BYTES,
    what: "a CSV. Drop a .csv file here",
  },
  linkedIn: {
    ext: /\.(zip|csv)$/i,
    type: /zip|csv/,
    max: 50 * 1048576,
    what: "LinkedIn's download. Drop the .zip LinkedIn sent you here",
  },
} as const;

export type DropKind = keyof typeof DROPS;

export const LINKEDIN_EXPORT_URL = "https://www.linkedin.com/mypreferences/d/download-my-data";

export function sizeOf(n: number): string {
  if (n < 1024) return `${n} bytes`;
  if (n < 1048576) return `${Math.round(n / 1024)} KB`;
  return `${(n / 1048576).toFixed(1).replace(/\.0$/, "")} MB`;
}

/** One file of the box's type, not empty and not too large; else the sentence that refused it. */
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

export const count = (n: number) => n.toLocaleString("en-US");

const counted = (n: number, one: string, many: string) => `${count(n)} ${n === 1 ? one : many}`;

export const csvLanded = (r: CsvRead) => r.rows > 0;

export function csvLine(r: CsvRead): string {
  if (r.rows === 0) return "It has no rows under its header.";
  return `Atlas is reading ${counted(r.rows, "row", "rows")} into People: they'll show on its pages once read.`;
}

export const linkedInLanded = (r: LinkedInRead) => r.connections > 0;

export function linkedInLine(r: LinkedInRead): string {
  if (r.connections === 0) return "It has no connections in it.";
  return `Atlas is reading ${counted(r.connections, "connection", "connections")} into People: they'll show on its pages once read, and a newer file shows who moved.`;
}

export function linkedInStatus(f: LinkedInFile, zone?: Zone): string {
  if (!f.at) return "No file yet.";
  const at = dayOf(Date.parse(f.at), zone);
  const day = at.toLocaleDateString("en-US", {
    day: "numeric",
    month: "short",
    ...(at.getFullYear() === dayOf(Date.now(), zone).getFullYear() ? {} : { year: "numeric" }),
  });
  return `Last file: ${day} · ${counted(f.connections, "connection", "connections")}${
    f.stale ? ". It is over three months old; a fresh one shows who changed jobs." : "."
  }`;
}
