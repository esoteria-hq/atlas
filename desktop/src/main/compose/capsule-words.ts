// The notes the capsule's line says of a press itself while Compose works (beside the engine's
// Status line, never a list of steps), and how long an answer stays up to be read.
import { answerWords, revealMs } from "../../shared/capsule-pace";
import type { NoticeAct } from "../../preload/bridge";
import { OUT_OF_REACH } from "../../shared/reach";

export const CANT_SEE = "Can't see your screen. Going by your words.";
export const RECONNECTING = "Reconnecting to Atlas";

/** While Atlas works, once the picture is taken and sent (P17): a note on the press itself. */
export const lookingAt = (name: string) => `Looking at ${name}`;

/** The look row when Atlas did not look (P18, REVIEW-1-3 F1): `{name}` is the app's name for a
 * never-look app or browser, the page's host for a never-look page; else the app. */
export const neverLooksAt = (name: string) => `Atlas never looks at ${name}.`;
export const PRIVATE_WINDOW = "Atlas didn't look at a private window.";
export const couldNotSee = (name: string) => `Atlas couldn't see ${name}.`;
export const COULD_NOT_SEE_SCREEN = "Atlas couldn't see your screen.";
export const CANT_READ_WINDOWS = "Atlas can't read windows yet.";
export const NO_WINDOW = "No window was in front.";
export const PICTURE_FAILED = "The picture didn't take. Going by your words.";
/** Words said over Atlas's window fit two or more phrases there (P34): both are on the page, so the
 * capsule says it in one row; the window's status region names them. */
export const WHICH = "Two phrases match. Say one in full.";

// Old Atlas's reading clock (apps/desktop/src/main/assist/pill.ts): 150 words a minute, as a
// floating box is read, after a beat; never less than 8 s nor more than a minute.
const SHORTEST_MS = 8_000;
const LONGEST_MS = 60_000;
const LEAD_MS = 4_000;
const WORDS_PER_SECOND = 2.5;

/** How long an answer stays before it hides itself: written out a word at a time, then read. */
export function readingMs(text: string): number {
  const words = answerWords(text);
  const reading = Math.min(
    LONGEST_MS,
    Math.max(SHORTEST_MS, LEAD_MS + (words / WORDS_PER_SECOND) * 1000),
  );
  return revealMs(text) + reading;
}

/** How long a drafted card waits in the capsule for the rep's click (Approvals keeps it after). */
export const CARD_MS = 60_000;

/** A settled answer (a click back in the user's app, P22) stands at least this long. */
export const SETTLED_MS = 20_000;

/** Answers with no card and no Tab hint that teach "hold the key to ask more" (P22). */
export const ASK_MORE_ANSWERS = 3;

/** How long such an answer shows before it counts as taught. */
export const ASK_MORE_SEEN_MS = 2_000;

/** How long Tab types an insertable answer in (P7): then it goes back to the apps. */
export const TAB_MS = 30_000;

/** How long questions wait for the rep's answer. */
export const QUESTIONS_MS = 5 * 60_000;

/** Why Compose won't listen now, said in the capsule with the key that fixes it (P8). */
export const OPEN_ATLAS: NoticeAct = { label: "Open Atlas", does: "open-atlas" };
/** A press held on the user's own AI: Settings › Model, which carries it on. */
export const OPEN_MODEL: NoticeAct = { label: "Open Settings › Model", does: "model-settings" };
export const NOT_SET_UP = { text: "Finish setting up Atlas.", act: OPEN_ATLAS };
export const SIGNED_OUT = { text: "Atlas is signed out.", act: OPEN_ATLAS };
export const UNREACHABLE = { text: OUT_OF_REACH };
