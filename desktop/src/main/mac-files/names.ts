// Where a file name the engine sends meets the names on this Mac's disk. The model retypes a name it
// was shown, and macOS writes characters that look like others: a narrow no-break space (U+202F)
// before AM or PM in a screenshot's name, a no-break space, an accent kept as its own mark (NFD).
// A name not there as spelled matches the one name that is the same with every Unicode space a
// plain space, both in NFC. When none does, the refusal carries the folder's closest names, so the
// model can try again or tell the user, never only "isn't on this Mac" (live run be8e811b,
// 2026-11-07).
import { lstat, readdir, realpath } from "node:fs/promises";
import { join, sep } from "node:path";
import { errorCode } from "../../shared/narrow";
import { folded } from "./words";

/** Names a refusal offers when the one asked isn't there. */
const CLOSEST = 3;

/** `name` as names are matched: every Unicode space a plain space, in NFC. */
export function nameKey(name: string): string {
  return name.normalize("NFC").replace(/\p{Zs}/gu, " ");
}

/** A path not on this Mac: `folder` is the deepest folder on its way that is (where it really
 * is), `closest` that folder's names nearest the one asked. */
export class NotOnDisk extends Error {
  readonly code = "ENOENT";
  constructor(
    readonly folder: string,
    readonly closest: readonly string[],
  ) {
    super(`Not on this Mac, looked for in ${folder}`);
  }
}

/** Whether a real path's name may be offered in a refusal: never one where passwords are kept. */
export type Nameable = (real: string) => boolean;

/** Where the absolute `path` really is, links followed, each part matched as `entryIn` does. */
export async function onDisk(path: string, nameable: Nameable): Promise<string> {
  try {
    return await realpath(path);
  } catch (error) {
    if (!missing(error)) throw error;
  }
  let at: string = sep;
  for (const part of path.split(sep).filter(Boolean)) {
    at = await realpath(await entryIn(at, part, nameable));
  }
  return at;
}

/** The entry `name` in the real folder `folder`, itself (a link not followed): by its own
 * spelling, else the one name with the same `nameKey`; else `NotOnDisk`. */
export async function entryIn(folder: string, name: string, nameable: Nameable): Promise<string> {
  const spelled = join(folder, name);
  try {
    await lstat(spelled);
    return spelled;
  } catch (error) {
    if (!missing(error)) throw error;
  }
  let names: string[];
  try {
    names = await readdir(folder);
  } catch (error) {
    if (!missing(error)) throw error;
    throw new NotOnDisk(folder, []);
  }
  const key = nameKey(name);
  const same = names.filter((entry) => nameKey(entry) === key);
  if (same.length === 1 && same[0] !== undefined) return join(folder, same[0]);
  if (!nameable(folder)) throw new NotOnDisk(folder, []);
  const visible = names.filter((entry) => name.startsWith(".") || !entry.startsWith("."));
  throw new NotOnDisk(folder, await closest(name, folder, visible, nameable));
}

/** The `CLOSEST` of `names` in `folder` nearest `name` by edits, case, accents and spaces aside,
 * each nameable both as named and where a link leads, as a folder's listing hides them. */
async function closest(
  name: string,
  folder: string,
  names: readonly string[],
  nameable: Nameable,
): Promise<string[]> {
  const asked = nameKey(folded(name));
  const ranked = names
    .map((entry) => ({ entry, edits: edits(asked, nameKey(folded(entry))) }))
    .sort((a, b) => a.edits - b.edits || (a.entry < b.entry ? -1 : 1));
  const offered: string[] = [];
  for (const { entry } of ranked) {
    if (offered.length === CLOSEST) break;
    const at = join(folder, entry);
    const leads = await realpath(at).catch(() => at);
    if (nameable(at) && nameable(leads)) offered.push(entry);
  }
  return offered;
}

/** The fewest single-character edits turning `a` into `b`. */
function edits(a: string, b: string): number {
  let previous = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i += 1) {
    const current = [i];
    for (let j = 1; j <= b.length; j += 1) {
      const swap = (previous[j - 1] ?? 0) + (a[i - 1] === b[j - 1] ? 0 : 1);
      current.push(Math.min((previous[j] ?? 0) + 1, (current[j - 1] ?? 0) + 1, swap));
    }
    previous = current;
  }
  return previous[b.length] ?? 0;
}

function missing(error: unknown): boolean {
  const code = errorCode(error);
  return code === "ENOENT" || code === "ENOTDIR";
}
