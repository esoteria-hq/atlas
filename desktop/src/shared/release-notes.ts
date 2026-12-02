// What a desktop version says is new: the notes `scripts/release_notes.py` writes for it
// (`desktop/release-notes/<version>.json`), read at the edge from the feed or this build's stamp.
// The release check (`desktop/scripts/check-release-notes.ts`) holds the file to the same rules,
// so a release never carries notes the app would refuse.
import { isRecord, readJson } from "./narrow";

/** A New line: a short name and one sentence of what the user can now do. */
export interface ReleaseHighlight {
  name: string;
  sentence: string;
}

/** One version's notes. Never empty: a version with nothing to say has no notes (null). */
export interface ReleaseNotes {
  new: readonly ReleaseHighlight[];
  /** Each a sentence: a fix of lost work or a broken everyday task. */
  fixed: readonly string[];
  /** The fixes too small for a line of their own: "Plus N smaller fixes." */
  moreFixes: number;
}

/** The most lines of each kind the notes show; the lines past them count as smaller fixes. */
export const MOST_LINES = 5;
/** The longest a New line's name may be, in characters: two to four words. */
export const MOST_NAME_LENGTH = 40;
/** The longest a sentence may be, in characters: twenty words and some room. */
export const MOST_SENTENCE_LENGTH = 160;
/** The most words a sentence may have. */
export const MOST_WORDS = 20;
/** The most smaller fixes a file may count. */
export const MOST_MORE_FIXES = 999;

/** What a notes file holds: notes to show, nothing (an urgent fix's release, committed empty), or
 * a shape the app would refuse, with what is wrong. */
export type CheckedReleaseNotes =
  { kind: "notes"; notes: ReleaseNotes } | { kind: "empty" } | { kind: "wrong"; problem: string };

/** Text that isn't blank and fits in `most` characters once trimmed. */
const isLineText = (value: unknown, most: number): value is string =>
  typeof value === "string" && value.trim() !== "" && value.trim().length <= most;

/** A sentence: line text of at most MOST_WORDS words. */
const isSentence = (value: unknown): value is string =>
  isLineText(value, MOST_SENTENCE_LENGTH) && value.trim().split(/\s+/).length <= MOST_WORDS;

const wrong = (problem: string): CheckedReleaseNotes => ({ kind: "wrong", problem });

/** The notes in `value` (the file's object, or the feed's `releaseNotes` text holding it), by the
 * notes' rules. Each kind keeps its first MOST_LINES lines, reads no further, and counts the rest
 * into the smaller fixes. */
export function checkReleaseNotes(value: unknown): CheckedReleaseNotes {
  const notes = typeof value === "string" ? readJson(value) : value;
  if (!isRecord(notes) || !Array.isArray(notes.new) || !Array.isArray(notes.fixed))
    return wrong('an object with "new" and "fixed" lists and a "more_fixes" count');
  const count = notes.more_fixes;
  if (typeof count !== "number" || !Number.isInteger(count) || count < 0 || count > MOST_MORE_FIXES)
    return wrong(`"more_fixes" is a whole number from 0 to ${MOST_MORE_FIXES}`);
  const added: ReleaseHighlight[] = [];
  for (const [at, line] of notes.new.slice(0, MOST_LINES).entries()) {
    if (!isRecord(line) || !isLineText(line.name, MOST_NAME_LENGTH) || !isSentence(line.sentence))
      return wrong(
        `New line ${at + 1}: a "name" of at most ${MOST_NAME_LENGTH} characters and a ` +
          `"sentence" of at most ${MOST_SENTENCE_LENGTH} characters and ${MOST_WORDS} words`,
      );
    added.push({ name: line.name.trim(), sentence: line.sentence.trim() });
  }
  const fixed: string[] = [];
  for (const [at, line] of notes.fixed.slice(0, MOST_LINES).entries()) {
    if (!isSentence(line))
      return wrong(
        `Fixed line ${at + 1}: a sentence of at most ${MOST_SENTENCE_LENGTH} characters and ` +
          `${MOST_WORDS} words`,
      );
    fixed.push(line.trim());
  }
  const cut =
    Math.max(0, notes.new.length - MOST_LINES) + Math.max(0, notes.fixed.length - MOST_LINES);
  const read: ReleaseNotes = { new: added, fixed, moreFixes: count + cut };
  return read.new.length || read.fixed.length || read.moreFixes
    ? { kind: "notes", notes: read }
    : { kind: "empty" };
}

/** The notes in `value`, or null when there are none or they break the notes' rules: the app then
 * says nothing of what is new, never an error. */
export function readReleaseNotes(value: unknown): ReleaseNotes | null {
  const checked = checkReleaseNotes(value);
  return checked.kind === "notes" ? checked.notes : null;
}
