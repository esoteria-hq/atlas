// The say registry: the say phrases showing in Atlas's window now, which the rep's words, said with
// the Compose key, run as a click would (app/shell/heard.ts). The shared hint and the Atlas line's
// moves register each phrase they show with a click, while it shows (components/say.tsx); an
// unseen hint registers nothing. Each says what it does said: it goes at once, or it changes or
// sends after a 5-second Undo shown where the phrase shows. A card's own phrases name their card
// and keep the lit-card path (store/voice.ts). The shell's phrases, on every screen but a takeover
// (app/shell/shell-phrases.ts), are each page's name, never a question: a page's own phrase with
// the same words comes first, and a page's name is also said after a way of going there ("open
// Approvals", "go to the Rolodex"). Two things showing the same words are never guessed between:
// said, they are refused (app/shell/heard.ts), and development warns of them; one thing shown twice
// (a card drawn twice) is one phrase. Words that aren't a phrase exactly are read by the engine
// against `phrasesToRead()`; a phrase that sends runs from them only when they plainly say to send
// (`sendsPlainly`).
import { atom } from "nanostores";
import { UNDO_MS } from "./voice";
import { keyedTimers } from "../lib/timers";

/** goes: opens, shows, drafts or runs something, at once. changes: after a 5-second Undo. sends:
 * the same, and from loose words only with a plain send word (`sendsPlainly`). */
export type SayEffect = "goes" | "changes" | "sends";

/** What a phrase does said, beside its click. A phrase that doesn't say is a change: said, it
 * waits out an Undo, which is never wrong, only slower. */
export interface SaidAs {
  effect?: SayEffect;
  /** What it does, as its countdown and the capsule say it: "Merging them". */
  doing?: string;
  /** Only a click does it; said, the capsule says it needs one. */
  clickOnly?: boolean;
  /** Its words in full where the screen cuts them short ("Who do I know at…?"): what loose words
   * are read against. */
  whole?: string;
  /** What saying it does, when that isn't its click: where the click waits out an Undo of its own
   * (Find a time's "Send the invite"), what that Undo runs, so the spoken phrase's Undo is the
   * only one. */
  spoken?: () => void;
}

/** A phrase showing now, as the rep's words are matched against it. */
export interface ShownPhrase {
  /** Who showed it: one hint or one Atlas line. */
  owner: string;
  words: string;
  effect: SayEffect;
  doing: string;
  clickOnly: boolean;
  /** Its words in full, when shown cut short. */
  whole: string | null;
  /** The card it is one of the words of: those keep the lit-card path. */
  card: string | null;
  /** The shell's, on every screen: a page's own phrase with the same words comes first. */
  shell: boolean;
  /** Its click, as it is now. */
  run: () => void;
  /** What saying it does, after its Undo for a change or a send: its click unless it says
   * otherwise. */
  spoken: () => void;
}

/** A spoken change waiting out its Undo where its phrase shows. */
export interface Saying {
  key: string;
  owner: string;
  /** The rep's words, as said ("do it"). */
  said: string;
  doing: string;
  at: number;
}

const DOING = "Doing it";

/** A phrase as `owner` shows it, with what it does said filled in. */
export const phraseOf = (
  owner: string,
  phrase: { words: string; run: () => void } & SaidAs,
  card: string | null = null,
): ShownPhrase => ({
  owner,
  words: phrase.words,
  effect: phrase.effect ?? "changes",
  doing: phrase.doing ?? DOING,
  clickOnly: phrase.clickOnly ?? false,
  whole: phrase.whole ?? null,
  card,
  shell: false,
  run: phrase.run,
  spoken: phrase.spoken ?? phrase.run,
});

/** The words as matched: case, punctuation, apostrophes and "please" set aside, so "Do it,
 * please." is "do it" and "whos gone quiet" is "Who's gone quiet?". */
export function fold(words: string): string {
  return words
    .toLowerCase()
    .replace(/['‘’]/g, "")
    .split(/[^\p{L}\p{N}]+/u)
    .filter((word) => word && word !== "please")
    .join(" ");
}

/** By who showed them, in the order they showed. */
const shown = new Map<string, readonly ShownPhrase[]>();
const warned = new Set<string>();

/** What `owner` shows now, replacing what it showed before; none takes it off. */
export function showPhrases(owner: string, phrases: readonly ShownPhrase[]): void {
  if (phrases.length === 0) {
    shown.delete(owner);
    return;
  }
  shown.set(owner, phrases);
  if (import.meta.env.DEV) warnTwice(owner, phrases);
}

export const hidePhrases = (owner: string) => shown.delete(owner);

/** Every phrase showing, in the order they showed. */
export const phrasesNow = (): ShownPhrase[] => [...shown.values()].flat();

const SHELL = "shell";

/** The shell's phrases, each going at once, in place of those it showed before. */
export function showShellPhrases(
  phrases: readonly { words: string; doing: string; run: () => void }[],
): void {
  showPhrases(
    SHELL,
    phrases.map((phrase) => ({ ...phraseOf(SHELL, { ...phrase, effect: "goes" }), shell: true })),
  );
}

export const hideShellPhrases = () => void hidePhrases(SHELL);

/** A page's name said with a way of going there before it, and "page" after: "open approvals",
 * "go to the rolodex", "show me my routines", "take me to the settings page". Folded words. */
const GOING =
  /^(?:(?:open|go to|go|show me|show|take me to|take me|bring up) )?(?:(?:the|my) )?(.+?)(?: page)?$/;

/** The phrases showing whose words these are exactly, as folded: a page's own first, else the
 * shell's, its words alone or a page's name after a way of going there. One per thing showing them
 * (a card drawn twice is one thing, the one it showed last); two or more are two things by one
 * name, which the caller refuses rather than guess between. */
export function phrasesSaid(words: string): ShownPhrase[] {
  const said = fold(words);
  if (!said) return [];
  const now = phrasesNow();
  const page = now.filter((phrase) => !phrase.shell);
  const shell = now.filter((phrase) => phrase.shell);
  const going = said.replace(GOING, "$1");
  for (const [phrases, as] of [
    [page, said],
    [shell, said],
    [shell, going],
  ] as const) {
    const fit = phrases.filter((phrase) => fold(phrase.words) === as);
    if (fit.length > 0) return onePerThing(fit);
  }
  return [];
}

/** What shows a phrase: its card when it is one of a card's words, else who showed it. */
const thingOf = (phrase: ShownPhrase) => phrase.card ?? phrase.owner;

/** Each thing's phrase once, the one it showed last. */
const onePerThing = (phrases: readonly ShownPhrase[]) => [
  ...new Map(phrases.map((phrase) => [thingOf(phrase), phrase])).values(),
];

/** The phrases loose words may mean, for the engine's reader: each set of words once (a page's
 * own, the one that showed last, before the shell's), a page's own first; two things by one name
 * are refused as saying it exactly is. A card's own words are left to the lit card's verbs. */
export function phrasesToRead(): ShownPhrase[] {
  const now = phrasesNow().filter((phrase) => !phrase.card);
  const page = new Map<string, ShownPhrase>();
  for (const phrase of now.filter((one) => !one.shell)) page.set(fold(phrase.words), phrase);
  const shell = now.filter((phrase) => phrase.shell && !page.has(fold(phrase.words)));
  return [...page.values(), ...shell];
}

/** The phrase as its owner shows it now, if it still does. */
export function shownNow(phrase: ShownPhrase): ShownPhrase | undefined {
  const words = fold(phrase.words);
  return shown.get(phrase.owner)?.find((now) => fold(now.words) === words);
}

// Words that plainly say to send, and words that take a send back; the engine's reader keeps the
// same lists (atlas/harness/app_act_reading.py).
const SEND_WORDS = new Set(["send", "approve", "approved", "yes"]);
const TAKEN_BACK = new Set(["no", "not", "dont", "never"]);

/** Whether `said` may run `phrase`: always one that sends nothing; one that sends only on its own
 * words, or on words with a plain send word ("send it", "yes", "go ahead") and nothing taking it
 * back ("don't send it"). Checked without the model, whatever the reader chose. */
export function sendsPlainly(said: string, phrase: ShownPhrase): boolean {
  const words = fold(said);
  if (phrase.effect !== "sends" || words === fold(phrase.words)) return true;
  const each = words.split(" ");
  if (each.some((word) => TAKEN_BACK.has(word))) return false;
  return each.some((word) => SEND_WORDS.has(word)) || ` ${words} `.includes(" go ahead ");
}

function warnTwice(owner: string, phrases: readonly ShownPhrase[]) {
  for (const phrase of phrases.filter((one) => !one.shell)) {
    const words = fold(phrase.words);
    const twice = phrasesNow().some(
      (other) =>
        other.owner !== owner &&
        !other.shell &&
        fold(other.words) === words &&
        thingOf(other) !== thingOf(phrase) &&
        // Only the lit card shows its words: two cards' together is the light moving between them.
        !(other.card && phrase.card),
    );
    if (twice && !warned.has(words)) {
      warned.add(words);
      console.warn(`“${phrase.words}” shows twice on this screen; saying it is refused.`);
    }
  }
}

/** The spoken changes waiting out their Undo, each where its phrase shows. */
export const $saying = atom<readonly Saying[]>([]);
const timers = keyedTimers<string>();

/** Said: waits out the Undo, then does what saying the phrase does as it is then, if its phrase
 * still shows where it was said. Saying it again starts the Undo again. */
export function waitOut(phrase: ShownPhrase, said: string): void {
  const key = `${phrase.owner} ${fold(phrase.words)}`;
  const saying = { key, owner: phrase.owner, said, doing: phrase.doing, at: Date.now() };
  $saying.set([...$saying.get().filter((s) => s.key !== key), saying]);
  timers.start(key, UNDO_MS, () => {
    undoSaying(key);
    shownNow(phrase)?.spoken();
  });
}

export function undoSaying(key: string): void {
  timers.cancel(key);
  $saying.set($saying.get().filter((s) => s.key !== key));
}
