// What the rep's words, said with the Compose key over Atlas's window, do here, answered to main as
// the outcome the capsule says (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md). First
// the say phrases showing (store/say.ts): words that are one exactly do what clicking it does, so a
// phrase on screen beats any stand-in word, and words two things on screen go by are refused. Else
// the engine reads them (`compose.app_act`, on the window's own socket) with the phrases showing
// and whether a card is lit: the one phrase they fit runs as if said exactly, two or more are
// asked between and none runs, and a verb lands on the lit card, brought into view, which carries
// it out (an approval card at once, a card Atlas proposed after its Undo; a change said to a
// routine Atlas proposed in a chat or a page's ask goes
// there instead, cancelling the proposal). A phrase that sends runs from loose words only with a
// plain send word, checked here again without the model. What they did is decided from what is on
// screen as the reading lands. Anything else goes into the window (store/conversation.ts): a
// question Atlas waits on in the chat, else the open chat, else the page's ask (which refuses them
// while still answering), else a new chat Atlas switches to, each told what was on screen. So are
// words the engine couldn't read, which are never lost; a stand-in word with no card lit goes to
// that question or an open chat ("yes" answers Atlas there) and is refused anywhere else. Only
// words whose press the rep stopped, or that nothing can take now (Atlas not reached), are left to
// main.
import { CARD_CHANGED, NEEDS_A_CLICK } from "../../../shared/heard-words";
import type {
  ComposeAppActParams,
  ComposeAppActResult,
  OnScreen,
  SayPhraseShown,
} from "../../../contract/generated";
import type { HeardOutcome, Hearing } from "../../../preload/bridge";
import { spokenFigure } from "../../../shared/money";
import { targetNow } from "../../store/conversation";
import { mainKeyInView } from "./lit-in-view";
import {
  phrasesSaid,
  phrasesToRead,
  type ShownPhrase,
  sendsPlainly,
  shownNow,
  waitOut,
} from "../../store/say";
import {
  $arrived,
  $asking,
  $groupsLit,
  $needsClick,
  actableCard,
  actableNow,
  ask,
  dropAsking,
  type Heard,
  hear,
  lightNext,
  litBy,
  litNow,
  show,
  takesSpokenYes,
  UNDO_MS,
  undoHeard,
} from "../../store/voice";

export const NO_CARD_HERE = "No card here for Atlas to act on.";
export { CARD_CHANGED, NEEDS_A_CLICK } from "../../../shared/heard-words";
/** A waiting card whose yes acts through a lost connection (R76). */
export const waitsOnWords = (app: string) => `Reconnect ${app} first.`;
export const NO_DRAFT_HERE = "Only a draft takes your figure.";
export const CANT_CHANGE_HERE = "This one can't be changed here.";
export const CANT_PUT_ASIDE_HERE = "This one can't be put aside here.";
export const ONLY_CARD_HERE = "This is the only card here.";
export const TWO_BY_ONE_NAME = "Two things share that name. Click one.";

const UNHANDLED: HeardOutcome = { kind: "unhandled" };
const WITH_UNDO = `in ${UNDO_MS / 1000} seconds. Undo is on the card.`;
const ON_THE_PAGE = `in ${UNDO_MS / 1000} seconds. Undo is on the page.`;
// compose.app_act's bounds (atlas/api/contracts/compose.py): past them, the shell's go first.
const READ_AT_MOST = 60;
const PHRASE_CHARS = 200;
// The on-screen record's bounds (OnScreen there): longer words are cut here, never refused.
const PAGE_CHARS = 200;
const KIND_CHARS = 60;
const SUMMARY_CHARS = 300;

/** The window as the words reach it: the engine's reading, the waiting drafts newest first, the
 * page's name, and a new chat. */
export interface HeardIn {
  read(asked: ComposeAppActParams): Promise<ComposeAppActResult>;
  drafts(): readonly string[];
  /** The page's name as the rep sees it ("Dana Whitfield · Rolodex"). */
  page(): string;
  /** Asks the words in a new chat the window switches to, Back returning to the page; false when
   * Atlas can't be reached, and nothing is sent. */
  newChat(words: string, onScreen: OnScreen): boolean;
  /** The card lit for verbs as the Compose key went down over the window (F1), null when none
   * was; undefined when the window wasn't told of the key going down. */
  litAtKeyDown?(): string | null | undefined;
}

/** The lit card a verb may land on: none while a card that takes no verbs is lit by arrival. */
export function litForVerbs(onPage: Pick<HeardIn, "drafts">): string | null {
  const lit = litNow(onPage.drafts());
  const arrived = $arrived.get();
  return arrived && arrived !== lit ? null : lit;
}

/** Works out what the words do here and does it. Never rejects: words whose press stopped while
 * they were read, or that nothing here can take now, are left to main. */
export async function heardInAtlas(hearing: Hearing, onPage: HeardIn): Promise<HeardOutcome> {
  const { words } = hearing;
  if (hearing.confirmed) {
    dropAsking();
    return intoTheWindow(words, onPage);
  }
  const said = phrasesSaid(words);
  if (said.length > 1) return refused(TWO_BY_ONE_NAME);
  const [phrase] = said;
  // Words that never reach the lit card (a page's phrase, the window) end its question too. A
  // card's phrase that only opens something ("Tell Atlas") decides nothing, so it runs as said.
  if (phrase && (!phrase.card || phrase.effect === "goes")) {
    dropAsking();
    return onPhrase(phrase, words);
  }
  // A card's own words said exactly ("Add it") are that card's, never the user's words for a
  // chat: if the lit card can't take them, they need a click on it.
  const cardSaid = phrase?.card ?? null;
  const loose = new Map(
    phrasesToRead()
      .slice(0, READ_AT_MOST)
      .map((one, i) => [`p${i + 1}`, one]),
  );
  // F1: the words were said to the card lit as the key went down; a light moved since (while
  // they were transcribed or read) is caught in onLitCard, and the verb goes nowhere.
  const atKeyDown = onPage.litAtKeyDown?.();
  const lit = atKeyDown === undefined ? litForVerbs(onPage) : atKeyDown;
  const yesWord = lit ? actableCard(lit)?.yesWord : undefined;
  const asked: ComposeAppActParams = {
    words,
    phrases: [...loose].map(([id, one]) => forReader(id, one)),
    card_lit: lit !== null,
    question_waits: targetNow()?.kind === "question",
    ...(yesWord ? { yes_word: yesWord } : {}),
    // V7's param (Q-R6): a question waits on the lit card, so "yes" and "no" answer it.
    ...confirmWaits(lit),
  };
  const reading = await onPage.read(asked).catch(() => null);
  if (hearing.dropped()) return UNHANDLED;
  if (!reading) {
    dropAsking();
    return held(cardSaid);
  }
  if (reading.verb === "phrase") {
    dropAsking();
    const chosen = reading.phrase_ids.map((id) => loose.get(id));
    return onLoose(chosen, words) ?? held(cardSaid);
  }
  return onLitCard(reading, words, onPage, lit, cardSaid);
}

/** Words that are no phrase and no card word would go into the window as the user's own: held,
 * unsent, for the capsule to show until the user sends them back confirmed. A card's own shown
 * words said exactly (`cardSaid`) are that card's, never the user's words for a chat: they need a
 * click on it instead. */
const held = (cardSaid: string | null): HeardOutcome =>
  cardSaid ? refused(NEEDS_A_CLICK, cardSaid) : { kind: "review" };

/** Words the user sent from the capsule's review, into the window with what it shows: to the most
 * specific conversation target showing, else a new chat; left to main when that can't take them. */
function intoTheWindow(words: string, onPage: HeardIn): HeardOutcome {
  const onScreen = onScreenNow(onPage);
  const target = targetNow();
  if (target) {
    const took = target.take(words, onScreen);
    if (took === true) return sentTo(target.kind);
    if (took && "acted" in took) {
      const doing = took.acted.replace(/\.$/, "");
      return acted(took.acted, capsuleShort(doing));
    }
    return took ? refused(took.refused) : UNHANDLED;
  }
  return onPage.newChat(words, onScreen) ? sentTo("new-chat") : UNHANDLED;
}

/** What the window shows as the words land: the page's name, and the lit card if one is. */
function onScreenNow(onPage: HeardIn): OnScreen {
  const lit = litForVerbs(onPage);
  const card = lit ? actableCard(lit) : undefined;
  return {
    page: clipped(onPage.page() || "Atlas", PAGE_CHARS),
    card:
      lit && card
        ? {
            id: lit,
            kind: clipped(card.kind, KIND_CHARS),
            summary: clipped(card.summary || card.kind, SUMMARY_CHARS),
          }
        : null,
  };
}

const clipped = (words: string, most: number) =>
  words.length > most ? `${words.slice(0, most - 1).trimEnd()}…` : words;

/** A phrase as the reader is sent it: in full where the screen cuts it short. */
const forReader = (id: string, phrase: ShownPhrase): SayPhraseShown => ({
  id,
  words: (phrase.whole ?? phrase.words).slice(0, PHRASE_CHARS),
  sends: phrase.effect === "sends",
});

/** The phrases the reader says loose words fit, as the screen shows them now: two or more are
 * asked between and none runs; one runs as if said exactly, unless it sends and the words don't
 * plainly say so. Null when none runs: one gone from the screen, one not sent, a send dropped. */
function onLoose(chosen: readonly (ShownPhrase | undefined)[], words: string): HeardOutcome | null {
  const now = chosen.map((phrase) => phrase && shownNow(phrase));
  if (!now.every((phrase) => phrase !== undefined)) return null;
  const [only, ...more] = now;
  if (more.length > 0) return { kind: "which", phrases: now.map((phrase) => phrase.words) };
  if (!only) return null;
  if (phrasesSaid(only.words).length > 1) return refused(TWO_BY_ONE_NAME);
  return sendsPlainly(words, only) ? onPhrase(only, words) : null;
}

/** A phrase showing, said: one that goes runs at once, a change or a send waits out its Undo where
 * the phrase shows, and a click-only one needs a click. */
function onPhrase(phrase: ShownPhrase, words: string): HeardOutcome {
  if (phrase.clickOnly) return refused(NEEDS_A_CLICK);
  if (phrase.effect === "goes") {
    phrase.spoken();
    return acted(`${phrase.doing}.`, capsuleShort(phrase.doing));
  }
  waitOut(phrase, words);
  return acted(`${phrase.doing} ${ON_THE_PAGE}`, capsuleShort(phrase.doing));
}

/** The verb read, carried out on the lit card on screen now, or why not. With no card lit, a
 * stand-in word ("yes", "send it") is the rep's answer in an open chat, and refused elsewhere. */
function onLitCard(
  read: ComposeAppActResult,
  words: string,
  onPage: HeardIn,
  saidTo: string | null,
  cardSaid: string | null = null,
): HeardOutcome {
  const { verb } = read;
  const asking = $asking.get();
  if (asking) {
    // Whatever is said next, the question goes; a second yes to the same card, as it was asked
    // of, sends the yes with how the card was lit when the first was said.
    dropAsking();
    const second = verb === "confirm" || verb === "approve";
    const card = second && saidTo === asking.target ? actableCard(asking.target) : undefined;
    if (card && litForVerbs(onPage) === saidTo && (card.revision ?? 1) === asking.revision) {
      // The refusals a first yes passes hold for the second: a connection lost meanwhile, or a
      // card made click-only, refuses it (REVIEW-1-2 fix A).
      if (card.waitsOn) return refused(waitsOnWords(card.waitsOn));
      if (card.clickOnly) return refused(NEEDS_A_CLICK, asking.target);
      hear({
        target: asking.target,
        verb: "approve",
        words,
        at: Date.now(),
        lit: asking.lit,
        confirming: true,
        ...(asking.confirmId ? { confirmId: asking.confirmId } : {}),
      });
      show(asking.target);
      return acted(`${card.yes}.`, capsuleShort(card.yes));
    }
    // "No", or another card word: the question goes and the word does nothing more; said again,
    // it acts on the card as it now stands.
    if (verb !== "next" && verb !== "none" && verb !== "phrase") return asked();
  }
  if (read.verb === "cancel") return held(cardSaid);
  if (read.verb === "confirm")
    return onLitCard({ ...read, verb: "approve" }, words, onPage, saidTo, cardSaid);
  if (read.verb === "none" || read.verb === "phrase" || (read.verb === "value" && !read.amount)) {
    return held(cardSaid);
  }
  // F1: a verb acts on the card that was lit when it was said. Lit differently once the words are
  // read (a newer card arrived, the light fell to another), it goes nowhere and says so; it never
  // falls through to whichever card is lit now.
  if (read.verb !== "next" && litForVerbs(onPage) !== saidTo) return refused(CARD_CHANGED);
  // R205: a verb acts only while the lit card's main key is in view; out of view, the user can't
  // see which card it would land on, so it needs a click (the capsule's Open shows the card).
  const litNowForVerbs = litForVerbs(onPage);
  if (read.verb !== "next" && litNowForVerbs && !mainKeyInView(litNowForVerbs))
    return refused(NEEDS_A_CLICK, litNowForVerbs);
  // A lit card group takes no spoken verb, only a click: a yes, a no or a figure said to it needs
  // a click, its key in view or not, and never goes into the chat as the user's words. A change
  // in words still goes to Atlas.
  if (!litNowForVerbs && $groupsLit.get() > 0 && read.verb !== "next" && read.verb !== "revise")
    return refused(NEEDS_A_CLICK);
  // A yes that can only fail through a lost connection is heard by nothing, picked or not (R76).
  const waits = read.verb === "approve" ? actableCard(litForVerbs(onPage) ?? "")?.waitsOn : null;
  if (waits) return refused(waitsOnWords(waits));
  // A card lit by arrival the user has not picked (N6): until the engine's spoken confirm exists,
  // only safe words act on it (Not now that sets it aside, a change, a figure, "next"); anything
  // else needs a click, and nothing is heard for it.
  // With the engine holding the first-three count (V7, Q-R4), a yes or a dismiss acts on it too:
  // the yes asked about first while the count is under three, at once after.
  const arrived = $arrived.get();
  if (arrived && read.verb !== "next") {
    const mine = litForVerbs(onPage) === arrived ? actableCard(arrived) : undefined;
    const counted = !!mine?.rule && mine.rule !== "absent";
    const safe =
      mine &&
      (read.verb === "revise" ||
        read.verb === "value" ||
        (read.verb === "not_now" && mine.putsAside && !mine.notNowDismisses) ||
        (counted && (read.verb === "approve" || read.verb === "dismiss")));
    if (!safe) return refused(NEEDS_A_CLICK, arrived);
  }
  const shown = actableNow(onPage.drafts());
  const target = litForVerbs(onPage);
  const card = target ? actableCard(target) : undefined;
  if (!target || !card) {
    const kind = targetNow()?.kind;
    const answers = kind === "chat" || kind === "question";
    return answers ? held(cardSaid) : refused(NO_CARD_HERE);
  }
  // How the card was lit as the words landed (Q-R3), sent with a spoken decide when its engine
  // holds the first-three count; an engine without it never receives the field.
  const rule = card.rule ?? "absent";
  const litAs = rule === "absent" ? undefined : litBy(target);
  const lit = litAs ? { lit: litAs } : {};
  // A card the user never asked for (lit only as the newest): a spoken yes or dismiss needs a
  // click and nothing reaches the engine (GLOSSARY, Lit card).
  const unasked = !takesSpokenYes(litBy(target), rule);
  const needsClick = (): HeardOutcome => {
    $needsClick.set(target);
    return refused(NEEDS_A_CLICK, target);
  };
  // A verb lands on its card in view, so what it does shows on a card the user can see.
  const land = (heard: Omit<Heard, "target" | "at">) => {
    hear({ ...heard, ...lit, target, at: Date.now() });
    show(target);
  };
  // An approval card's decision goes at once; a card Atlas proposed waits out its Undo.
  const goes = (doing: string) => (card.draft ? `${doing}.` : `${doing} ${WITH_UNDO}`);
  /** The window's words and the capsule's four, for something that goes. */
  const going = (doing: string): HeardOutcome => acted(goes(doing), capsuleShort(doing));
  switch (read.verb) {
    case "next":
      if (shown.length < 2) return refused(ONLY_CARD_HERE);
      lightNext(shown);
      return acted("Showing the next one.", "Showing the next one.");
    case "approve":
      if (unasked) return needsClick();
      // A click-only card hears it too, and says itself that it needs a click (card-voice.ts).
      if (!card.clickOnly && typeof rule === "object" && litAs) {
        // Under three of this kind (V7, Q-R5): the card asks first, and nothing goes yet.
        ask({
          target,
          question: rule.question,
          waitMs: rule.waitMs,
          revision: card.revision ?? 1,
          lit: litAs,
        });
        return asked();
      }
      land({ verb: "approve", words });
      return card.clickOnly ? refused(NEEDS_A_CLICK, target) : going(card.yes);
    case "not_now":
      if (!card.putsAside) return refused(CANT_PUT_ASIDE_HERE);
      // A card the user's own rule paused: its Not now is a dismiss, and so is the word.
      if (card.notNowDismisses) {
        if (unasked) return needsClick();
        land({ verb: "dismiss", words });
        return going("Dismissing it");
      }
      land({ verb: "not_now", words });
      return going("Setting it aside");
    case "dismiss":
      if (!card.putsAside) return refused(CANT_PUT_ASIDE_HERE);
      if (unasked) return needsClick();
      land({ verb: "dismiss", words });
      return going("Dismissing it");
    case "revise": {
      if (card.draft) {
        land({ verb: "revise", words, change: read.words ?? words });
        return acted("Changing it.", "Changing it.");
      }
      if (!card.change) return refused(CANT_CHANGE_HERE);
      const went = card.change(words, onScreenNow(onPage));
      if (went) undoHeard(target);
      return went ? sentTo(went) : UNHANDLED;
    }
    case "value": {
      if (!card.draft) return refused(NO_DRAFT_HERE);
      // A currency only when the words named one: else the engine takes the deal's own, or asks.
      const amount = read.amount ?? 0;
      land({ verb: "value", words, figure: { amount, currency: read.currency, book: read.book } });
      return going(`Setting it to ${spokenFigure(amount, read.currency)}`);
    }
  }
}

/** The words a capsule's done beat says for `doing` (FIX-SPEC-PILL P4): the doing itself when it is
 * four words or fewer ("Setting it aside."), else its verb on "it" ("Asking it.", "Turning it
 * on."), so the full sentence is said once, in the window. A verb whose next word isn't what "it"
 * could stand for keeps that word instead ("Going back.", "Telling Atlas."). A money figure is one
 * word. */
export function capsuleShort(doing: string): string {
  const words = doing.trim().split(/\s+/).filter(Boolean);
  if (words.length <= 4) return `${words.join(" ")}.`;
  const [verb = "Doing", next = ""] = words;
  if (/^(on|off)$/i.test(next)) return `${verb} it ${next.toLowerCase()}.`;
  return /^(back|away|Atlas)$/.test(next) ? `${verb} ${next}.` : `${verb} it.`;
}

/** V7's `confirm_waits` on a reading (Q-R6): only while a question waits on the lit card. */
const confirmWaits = (lit: string | null): Record<string, boolean> =>
  lit !== null && $asking.get()?.target === lit ? { confirm_waits: true } : {};

/** The card asked its question, in the window, on the card the user is looking at (Q-R7): the
 * capsule says nothing. */
const asked = (): HeardOutcome => ({ kind: "asked" });

/** Something ran: the window's words, and the capsule's (four words at most, P4). */
const acted = (notice: string, short: string): HeardOutcome => ({ kind: "acted", notice, short });
const sentTo = (to: Extract<HeardOutcome, { kind: "sent" }>["to"]): HeardOutcome => ({
  kind: "sent",
  to,
});
/** Nothing ran, and why; `card`: the lit card that needs a click, which the capsule's `Open`
 * shows (P8). */
const refused = (notice: string, card?: string): HeardOutcome =>
  card ? { kind: "refused", notice, card } : { kind: "refused", notice };
