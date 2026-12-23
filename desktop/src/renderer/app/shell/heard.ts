// What the user's words, said with the Compose key over Atlas's window, do here
// (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md).
import {
  CARD_CHANGED,
  cantForgetFigure,
  NEEDS_A_CLICK,
  NO_FIGURE_HERE,
} from "../../../shared/heard-words";
import {
  type ComposeAppActParams,
  type ComposeAppActResult,
  LONGEST_CARD_KIND,
  LONGEST_CARD_SUMMARY,
  LONGEST_PAGE_NAME,
  LONGEST_PHRASE,
  MOST_PHRASES,
  type OnScreen,
  type SayPhraseShown,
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
export const waitsOnWords = (app: string) => `Reconnect ${app} first.`;
export const NO_DRAFT_HERE = "Only a draft takes your figure.";
export const CANT_CHANGE_HERE = "This one can't be changed here.";
export const CANT_PUT_ASIDE_HERE = "This one can't be put aside here.";
export const ONLY_CARD_HERE = "This is the only card here.";
export const TWO_BY_ONE_NAME = "Two things share that name. Click one.";

const UNHANDLED: HeardOutcome = { kind: "unhandled" };
const WITH_UNDO = `in ${UNDO_MS / 1000} seconds. Undo is on the card.`;
const ON_THE_PAGE = `in ${UNDO_MS / 1000} seconds. Undo is on the page.`;

export interface HeardIn {
  follow?: Hearing["follow"];
  read(asked: ComposeAppActParams): Promise<ComposeAppActResult>;
  drafts(): readonly string[];
  page(): string;
  /** False when Atlas can't be reached, and nothing is sent. */
  newChat(words: string, onScreen: OnScreen): boolean;
  /**
   * The card lit as the Compose key went down; null when none, undefined when the window wasn't
   * told.
   */
  litAtKeyDown?(): string | null | undefined;
}

export function litForVerbs(onPage: Pick<HeardIn, "drafts">): string | null {
  const lit = litNow(onPage.drafts());
  const arrived = $arrived.get();
  return arrived && arrived !== lit ? null : lit;
}

/**
 * Works out what the words do here and does it. Never rejects: what nothing here can take is left
 * to main.
 */
export async function heardInAtlas(hearing: Hearing, onPage: HeardIn): Promise<HeardOutcome> {
  const { words } = hearing;
  const said = phrasesSaid(words);
  if (said.length > 1) return refused(TWO_BY_ONE_NAME);
  const [phrase] = said;
  if (phrase && (!phrase.card || phrase.effect === "goes")) {
    dropAsking();
    return onPhrase(phrase, words, onPage.follow);
  }
  const cardSaid = phrase?.card ?? null;
  const loose = new Map(
    phrasesToRead()
      .slice(0, MOST_PHRASES)
      .map((one, i) => [`p${i + 1}`, one]),
  );
  const atKeyDown = onPage.litAtKeyDown?.();
  const lit = atKeyDown === undefined ? litForVerbs(onPage) : atKeyDown;
  const yesWord = lit ? actableCard(lit)?.yesWord : undefined;
  const asked: ComposeAppActParams = {
    words,
    phrases: [...loose].map(([id, one]) => forReader(id, one)),
    card_lit: lit !== null,
    question_waits: targetNow()?.kind === "question",
    ...(yesWord ? { yes_word: yesWord } : {}),
    ...confirmWaits(lit),
  };
  const reading = await onPage.read(asked).catch(() => null);
  if (hearing.dropped()) return UNHANDLED;
  if (!reading) {
    dropAsking();
    return sendOrRefuse(cardSaid, words, onPage);
  }
  if (reading.verb === "phrase") {
    dropAsking();
    const chosen = reading.phrase_ids.map((id) => loose.get(id));
    return onLoose(chosen, words, onPage.follow) ?? sendOrRefuse(cardSaid, words, onPage);
  }
  return onLitCard(reading, words, onPage, lit, cardSaid);
}

const sendOrRefuse = (cardSaid: string | null, words: string, onPage: HeardIn): HeardOutcome =>
  cardSaid ? refused(NEEDS_A_CLICK, cardSaid) : intoTheWindow(words, onPage);

function intoTheWindow(words: string, onPage: HeardIn): HeardOutcome {
  const onScreen = onScreenNow(onPage);
  const target = targetNow();
  if (target) {
    const took = target.take(words, onScreen, onPage.follow);
    if (took === true) return sentTo(target.kind);
    if (took && "acted" in took) {
      const doing = took.acted.replace(/\.$/, "");
      return acted(took.acted, capsuleShort(doing));
    }
    return took ? refused(took.refused) : UNHANDLED;
  }
  return onPage.newChat(words, onScreen) ? sentTo("new-chat") : UNHANDLED;
}

function onScreenNow(onPage: HeardIn): OnScreen {
  const lit = litForVerbs(onPage);
  const card = lit ? actableCard(lit) : undefined;
  return {
    page: clipped(onPage.page() || "Atlas", LONGEST_PAGE_NAME),
    card:
      lit && card
        ? {
            id: lit,
            kind: clipped(card.kind, LONGEST_CARD_KIND),
            summary: clipped(card.summary || card.kind, LONGEST_CARD_SUMMARY),
          }
        : null,
  };
}

const clipped = (words: string, most: number) =>
  words.length > most ? `${words.slice(0, most - 1).trimEnd()}…` : words;

const forReader = (id: string, phrase: ShownPhrase): SayPhraseShown => ({
  id,
  words: (phrase.whole ?? phrase.words).slice(0, LONGEST_PHRASE),
  sends: phrase.effect === "sends",
});

function onLoose(
  chosen: readonly (ShownPhrase | undefined)[],
  words: string,
  follow: Hearing["follow"],
): HeardOutcome | null {
  const now = chosen.map((phrase) => phrase && shownNow(phrase));
  if (!now.every((phrase) => phrase !== undefined)) return null;
  const [only, ...more] = now;
  if (more.length > 0) return { kind: "which", phrases: now.map((phrase) => phrase.words) };
  if (!only) return null;
  if (phrasesSaid(only.words).length > 1) return refused(TWO_BY_ONE_NAME);
  return sendsPlainly(words, only) ? onPhrase(only, words, follow) : null;
}

function onPhrase(phrase: ShownPhrase, words: string, follow: Hearing["follow"]): HeardOutcome {
  if (phrase.clickOnly) return refused(NEEDS_A_CLICK);
  if (phrase.effect === "goes") {
    phrase.spoken(follow);
    return acted(`${phrase.doing}.`, capsuleShort(phrase.doing));
  }
  waitOut(phrase, words);
  return acted(`${phrase.doing} ${ON_THE_PAGE}`, capsuleShort(phrase.doing));
}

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
    dropAsking();
    const second = verb === "confirm" || verb === "approve";
    const card = second && saidTo === asking.target ? actableCard(asking.target) : undefined;
    if (
      card &&
      litForVerbs(onPage) === saidTo &&
      (card.approval?.revision ?? 1) === asking.revision
    ) {
      if (card.waitsOn) return refused(waitsOnWords(card.waitsOn));
      if (card.clickOnly) return refused(NEEDS_A_CLICK, asking.target);
      hear({
        target: asking.target,
        verb: "approve",
        words,
        at: Date.now(),
        lit: asking.lit,
        confirm: {
          confirming: true,
          ...(asking.confirmId ? { id: asking.confirmId } : {}),
        },
      });
      show(asking.target);
      return acted(`${card.yes}.`, capsuleShort(card.yes));
    }
    if (verb !== "next" && verb !== "none" && verb !== "phrase") return asked();
  }
  if (read.verb === "cancel") return sendOrRefuse(cardSaid, words, onPage);
  if (read.verb === "confirm")
    return onLitCard({ ...read, verb: "approve" }, words, onPage, saidTo, cardSaid);
  if (read.verb === "none" || read.verb === "phrase" || (read.verb === "value" && !read.amount)) {
    return sendOrRefuse(cardSaid, words, onPage);
  }
  if (read.verb !== "next" && litForVerbs(onPage) !== saidTo) return refused(CARD_CHANGED);
  const litNowForVerbs = litForVerbs(onPage);
  if (read.verb !== "next" && litNowForVerbs && !mainKeyInView(litNowForVerbs))
    return refused(NEEDS_A_CLICK, litNowForVerbs);
  if (!litNowForVerbs && $groupsLit.get() > 0 && read.verb !== "next" && read.verb !== "revise")
    return refused(NEEDS_A_CLICK);
  const waits = read.verb === "approve" ? actableCard(litForVerbs(onPage) ?? "")?.waitsOn : null;
  if (waits) return refused(waitsOnWords(waits));
  const arrived = $arrived.get();
  if (arrived && read.verb !== "next") {
    const mine = litForVerbs(onPage) === arrived ? actableCard(arrived) : undefined;
    const counted = !!mine?.approval?.rule && mine.approval.rule !== "absent";
    const safe =
      mine &&
      (read.verb === "revise" ||
        read.verb === "value" ||
        read.verb === "forget_figure" ||
        (read.verb === "not_now" && mine.putsAside && !mine.approval?.notNowDismisses) ||
        (counted && (read.verb === "approve" || read.verb === "dismiss")));
    if (!safe) return refused(NEEDS_A_CLICK, arrived);
  }
  const shown = actableNow(onPage.drafts());
  const target = litForVerbs(onPage);
  const card = target ? actableCard(target) : undefined;
  if (!target || !card) {
    const kind = targetNow()?.kind;
    const answers = kind === "chat" || kind === "question";
    return answers ? sendOrRefuse(cardSaid, words, onPage) : refused(NO_CARD_HERE);
  }
  const rule = card.approval?.rule ?? "absent";
  const litAs = rule === "absent" ? undefined : litBy(target);
  const lit = litAs ? { lit: litAs } : {};
  // A card the user never asked for (lit only as the newest): a spoken yes or dismiss needs a
  // click and nothing reaches the engine.
  const unasked = !takesSpokenYes(litBy(target), rule);
  const needsClick = (): HeardOutcome => {
    $needsClick.set(target);
    return refused(NEEDS_A_CLICK, target);
  };
  const land = (heard: Omit<Heard, "target" | "at">) => {
    hear({ ...heard, ...lit, target, at: Date.now() });
    show(target);
  };
  const goes = (doing: string) => (card.draft ? `${doing}.` : `${doing} ${WITH_UNDO}`);
  const going = (doing: string): HeardOutcome => acted(goes(doing), capsuleShort(doing));
  switch (read.verb) {
    case "next":
      if (shown.length < 2) return refused(ONLY_CARD_HERE);
      lightNext(shown);
      return acted("Showing the next one.", "Showing the next one.");
    case "approve":
      if (unasked) return needsClick();
      if (!card.clickOnly && typeof rule === "object" && litAs) {
        ask({
          target,
          question: rule.question,
          waitMs: rule.waitMs,
          revision: card.approval?.revision ?? 1,
          lit: litAs,
        });
        return asked();
      }
      land({ verb: "approve", words });
      return card.clickOnly ? refused(NEEDS_A_CLICK, target) : going(card.yes);
    case "not_now":
      if (!card.putsAside) return refused(CANT_PUT_ASIDE_HERE);
      if (card.approval?.notNowDismisses) {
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
        land({ verb: "revise", words, detail: { change: read.words ?? words } });
        return acted("Changing it.", "Changing it.");
      }
      if (!card.change) return refused(CANT_CHANGE_HERE);
      const went = card.change(words, onScreenNow(onPage));
      if (went) undoHeard(target);
      return went ? sentTo(went) : UNHANDLED;
    }
    case "value": {
      if (!card.draft) return refused(NO_DRAFT_HERE);
      const amount = read.amount ?? 0;
      land({
        verb: "value",
        words,
        detail: { figure: { amount, currency: read.currency, book: read.book } },
      });
      return going(`Setting it to ${spokenFigure(amount, read.currency)}`);
    }
    case "forget_figure": {
      const reviewed = card.draft ? card.approval?.card : undefined;
      const cant = reviewed ? cantForgetFigure(reviewed) : NO_FIGURE_HERE;
      if (cant) return refused(cant);
      land({ verb: "value", words, detail: { figure: null } });
      return going("Forgetting your figure");
    }
  }
}

/**
 * The capsule's done beat for `doing`: four words or fewer as is, else its verb on "it" ("Asking
 * it.").
 */
export function capsuleShort(doing: string): string {
  const words = doing.trim().split(/\s+/).filter(Boolean);
  if (words.length <= 4) return `${words.join(" ")}.`;
  const [verb = "Doing", next = ""] = words;
  if (/^(on|off)$/i.test(next)) return `${verb} it ${next.toLowerCase()}.`;
  return /^(back|away|Atlas)$/.test(next) ? `${verb} ${next}.` : `${verb} it.`;
}

const confirmWaits = (lit: string | null): Record<string, boolean> =>
  lit !== null && $asking.get()?.target === lit ? { confirm_waits: true } : {};

const asked = (): HeardOutcome => ({ kind: "asked" });

const acted = (notice: string, short: string): HeardOutcome => ({ kind: "acted", notice, short });
const sentTo = (to: Extract<HeardOutcome, { kind: "sent" }>["to"]): HeardOutcome => ({
  kind: "sent",
  to,
});
const refused = (notice: string, card?: string): HeardOutcome =>
  card ? { kind: "refused", notice, card } : { kind: "refused", notice };
