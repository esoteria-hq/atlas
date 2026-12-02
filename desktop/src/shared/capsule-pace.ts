// The capsule's clock, which main and its renderer share (old Atlas apps/desktop/src/shared/
// pill-sheet.ts): how fast an answer is written out, how long the done beat holds, and how long the
// capsule's exit runs, so main parks the window only once the exit is over.

/** The capsule unfurls this long as a press shows it: from its closed length straight out. */
export const CAPSULE_OPEN_MS = 170;

/** The bead arrives (key down) in this long: opacity and a 0.96 scale. */
export const CAPSULE_BEAD_MS = 120;
/** A bead whose press was spoiled before it began fades this long, with no exit. */
export const CAPSULE_FADE_MS = 100;

/** An answer arrives whole and is written out a word at a time, this far apart. */
export const ANSWER_WORD_MS = 45;

/** The done beat (FIX-SPEC-PILL P4): a check in the orb's place, held this long with words beside
 * it, and this long with the check alone, before the exit. */
export const DONE_MS = 1_200;
export const DONE_CHECK_MS = 400;

/** The capsule's exit in two overlapping beats (P4): the line narrows to the bead, then the bead
 * fades and shrinks, starting FURL_OVERLAP_MS before the furl ends. */
export const FURL_MS = 140;
export const FOLD_MS = 80;
export const FURL_OVERLAP_MS = 40;
export const CAPSULE_CLOSE_MS = FURL_MS + FOLD_MS - FURL_OVERLAP_MS;

/** With a sheet also leaving, the capsule's exit starts with the sheet's, not after it. */
export const CAPSULE_SHEET_DELAY_MS = 0;
/** The sheet's own exit: its words fade, and it drops 8px and fades. */
export const SHEET_TEXT_OUT_MS = 100;
export const SHEET_CLOSE_MS = 140;

/** Esc and a click away close faster: everything fades this long, with no furl. */
export const CAPSULE_FAST_MS = 120;

/** What main waits before parking the window: the slowest exit on screen and a frame of slack. */
export const CLOSE_WITH_SHEET_MS =
  CAPSULE_SHEET_DELAY_MS + Math.max(CAPSULE_CLOSE_MS, SHEET_CLOSE_MS) + 40;
export const CLOSE_ALONE_MS = CAPSULE_CLOSE_MS + 40;
export const CLOSE_FAST_MS = CAPSULE_FAST_MS + 40;

/** The words an answer is written out in, as the capsule counts them (markdown marks aside). */
export function answerWords(text: string): number {
  return text
    .trim()
    .split(/\s+/)
    .filter((word) => /[\p{L}\p{N}]/u.test(word)).length;
}

/** How long writing out `text` takes. */
/** The longest an answer takes to be written out (P25): after a wait of seconds it lands whole in
 * 600 ms, not at 45 ms a word; short answers keep the word-by-word pace. */
export const REVEAL_MOST_MS = 600;

export const revealMs = (text: string): number =>
  Math.min(answerWords(text) * ANSWER_WORD_MS, REVEAL_MOST_MS);
