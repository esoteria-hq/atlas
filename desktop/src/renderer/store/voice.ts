// Speaking to Atlas inside its own window: the card a spoken verb acts on, and what Atlas heard.
import { atom } from "nanostores";
import type { ApprovalCard, ApprovalDecision, Book, OnScreen } from "../../contract/generated";
import { dropUndo, pushUndo } from "./undo";
import type { DraftSubmission } from "./card-drafts";
import type { CardEdits } from "./chat-cards";
import { keyedTimers } from "../lib/timers";
import type { CardLitBy, SpokenDecide, SpokenRule } from "../../shared/spoken-rule";

/** `not_now` sets the card aside until the morning; `dismiss` removes it for good. Saving a rule
 * (Always allow, an expired card's Always allow next time) is never said, only clicked. */
export type SpokenVerb =
  | Exclude<
      ApprovalDecision,
      | "do_it_myself"
      | "back_now"
      | "always_allow"
      | "save_draft"
      | "always_allow_next_time"
      | "never"
    >
  | "revise"
  | "value";

/** Payload carried with a pressed or spoken approval card decision. */
export interface HeardSubmission {
  /** A yes pressed in the card's editor: the user's edits, sent with it. */
  edits?: CardEdits;
  reviewedCard?: ApprovalCard;
  draft?: DraftSubmission;
  /** A draft's Send pressed with Allow these recipients chosen in its menu. */
  allowRecipients?: boolean;
}

/** Confirmation metadata for a second spoken yes on a card. */
export interface HeardConfirm {
  /** The engine's confirm id for a second yes it asked about. */
  id?: string;
  /** The second yes to a question the card asked. */
  confirming?: boolean;
}

/** Detail carried with a spoken revision or figure verb. */
export interface HeardDetail {
  /** A revision: the change asked for, in the user's words ("make it shorter"). */
  change?: string;
  /** The user's own figure for a draft: the amount, its currency only when their words named one,
   * and the book when they said one; null forgets the figure they gave. */
  figure?: { amount: number; currency: string | null; book: Book | null } | null;
}

export interface Heard {
  target: string;
  verb: SpokenVerb;
  /** The user's words, as said ("send it", "not now"). */
  words: string;
  /** When it was heard (ms), for the undo's countdown. */
  at: number;
  /**
   * Pressed, not said: on a card Atlas proposed, a click waits for Undo just as a spoken yes does.
   */
  pressed?: boolean;
  /** Spoken, on a card whose engine holds the first-three count: how its lit card was lit when the
   * words landed. Never on a pressed one. */
  lit?: CardLitBy;
  /** Edits, reviewed card snapshot, draft submission, and recipient rule flag for a decision. */
  submission?: HeardSubmission;
  /** Second-yes confirmation state for a spoken approval. */
  confirm?: HeardConfirm;
  /** Revision words or figure value for a `revise` or `value` verb. */
  detail?: HeardDetail;
}

/** How long a spoken yes on a card Atlas proposed waits for Undo before it goes. */
export const UNDO_MS = 5_000;

export const $target = atom<string | null>(null);

/** The question a lit card asks before its first spoken yes goes, one at a time. */
export interface Asking {
  target: string;
  question: string;
  endsAt: number;
  waitMs: number;
  revision: number;
  lit: CardLitBy;
  confirmId?: string;
}
export const $asking = atom<Asking | null>(null);
const askingClock = keyedTimers<string>();
/** Asks the question on its card; it goes by itself when its clock ends, with no sound or words. */
export function ask(asking: Omit<Asking, "endsAt">): void {
  askingClock.cancel("asking");
  const shown: Asking = { ...asking, endsAt: Date.now() + asking.waitMs };
  $asking.set(shown);
  askingClock.start("asking", asking.waitMs, () => {
    if ($asking.get() === shown) $asking.set(null);
  });
}
/** The question goes, and the card is the waiting card it was. */
export function dropAsking(): void {
  askingClock.cancel("asking");
  if ($asking.get()) $asking.set(null);
}
$target.listen((target) => {
  const asking = $asking.get();
  if (asking && target !== null && target !== asking.target) dropAsking();
  if (target !== null && $needsClick.get() === target) $needsClick.set(null);
});

/** A card that refused a spoken verb because the engine wants a click for it: it says "This one
 * needs a click." until something else is said or pressed on it. */
export const $needsClick = atom<string | null>(null);
/** The cards of a shut list: none wears the light, and a spoken verb lands on none of them until a
 * row is opened again. */
export const $unlit = atom<ReadonlySet<string>>(new Set());
/** Leaves these cards out of the light while their list is shut; the drop it gives back lets them
 * in again (the list reopened or went). */
export function unlight(ids: readonly string[]): () => void {
  if (ids.length === 0) return () => undefined;
  $unlit.set(new Set([...$unlit.get(), ...ids]));
  return () => {
    const left = new Set($unlit.get());
    for (const id of ids) left.delete(id);
    if (left.size !== $unlit.get().size) $unlit.set(left);
  };
}
/**
 * The card lit because it was open when Needs you first showed: the user has not picked it, so only
 * safe words act on it. Cleared when the light is moved. */
export const $arrived = atom<string | null>(null);
/**
 * The arrived card drawn held, with no breath: the page came back to its arrival state after a
 * close.
 */
export const $held = atom<string | null>(null);
/** Lights the card open on arrival. `takesVerbs`: it is a waiting card a spoken verb can land on;
 * `held`: it comes back lit without breathing (the page returned to its arrival state). */
export const arrive = (frameId: string, takesVerbs: boolean, held = false) => {
  $arrived.set(frameId);
  $held.set(held ? frameId : null);
  if (takesVerbs) $target.set(frameId);
};
export const leave = () => {
  $arrived.set(null);
  $held.set(null);
};
/** What is waiting out its undo, by card: each card's spoken or pressed verb keeps its own
 * countdown, so a second yes never cancels the first. */
export const $heard = atom<Readonly<Record<string, Heard>>>({});
/** `undo`: what ⌘Z does, where taking the verb back is more than dropping it. */
export const hear = (heard: Heard, undo = () => undoHeard(heard.target)) => {
  if ($asking.get()?.target === heard.target) dropAsking();
  if ($needsClick.get() === heard.target) $needsClick.set(null);
  const reviewedCard = heard.submission?.reviewedCard ?? actableCard(heard.target)?.approval?.card;
  if (reviewedCard && heard.submission?.reviewedCard !== reviewedCard)
    heard = { ...heard, submission: { ...heard.submission, reviewedCard } };
  $heard.set({ ...$heard.get(), [heard.target]: heard });
  if (heard.verb === "revise" || undoFor(heard) === 0) return;
  pushUndo({
    key: heardKey(heard.target),
    label: heard.verb === "approve" && heard.pressed ? heard.words : HEARD_LABEL[heard.verb],
    until: heard.at + undoFor(heard),
    undo,
  });
};

const HEARD_LABEL: Record<Exclude<SpokenVerb, "revise">, string> = {
  approve: "Approve",
  not_now: "Not now",
  dismiss: "Dismiss",
  try_again: "Try again",
  value: "Set value",
};
const heardKey = (target: string) => `heard:${target}`;

/** Who moved the light: the user, or the window by itself (the light falling to the next card). */
export type MovedBy = "user" | "window";
/**
 * The card the light was moved to from elsewhere, for the window to bring into view; each move is a
 * new request. Null while the user's pointer or focus moves the light. */
export const $inView = atom<{ card: string; by: MovedBy } | null>(null);

/** What a spoken decide carries: how its card was lit, and the confirm it answers; nothing for a
 * pressed one or on a card with no first-three rule. */
export const spokenOf = (heard: Heard): SpokenDecide | undefined =>
  heard.lit && !heard.pressed
    ? {
        lit: heard.lit,
        ...(heard.confirm?.id ? { confirmId: heard.confirm.id } : {}),
        ...(heard.confirm?.confirming ? { confirming: true } : {}),
      }
    : undefined;

/** How a lit card was lit, read as the words land: by its arrival (drawn open and lit as
 * the page first showed), by the user moving the light to it (a row opened, a notice, "next", a
 * click on its body, Tab or an arrow), or null: lit only because it is the newest showing (a
 * chat's newest waiting card the user never aimed at), which a spoken yes or dismiss can't act on.
 * The one place this is decided. */
export function litBy(
  cardId: string,
  target = $target.get(),
  arrived = $arrived.get(),
): CardLitBy | null {
  if (arrived === cardId) return "arrival";
  return target === cardId ? "opened" : null;
}

/** Whether a spoken yes or dismiss can act on a card lit so, which is also whether the card
 * invites one: a card with no first-three rule, unless lit by arrival; one with the rule (every
 * approval card), unless lit only as the newest. */
export const takesSpokenYes = (lit: CardLitBy | null, rule: SpokenRule): boolean =>
  rule === "absent" ? lit !== "arrival" : lit !== null;

/** How many times the user has aimed at a card: a press on the card already aimed at is a pick
 * too, which a chat opened again needs to tell from the aim left over from before. */
export const $aims = atom(0);

export const aim = (cardId: string) => {
  $aims.set($aims.get() + 1);
  if (cardId !== $arrived.get()) $arrived.set(null);
  if ($target.get() === cardId) return;
  $target.set(cardId);
  $inView.set(null);
};

/** How many card groups wear the light on screen now. A group takes no spoken verb, so a verb said
 * while one is lit needs a click and never goes into the chat as the user's words. */
export const $groupsLit = atom(0);
/** A card group is lit while it shows so; the drop it gives back lets the light go. */
export function lightGroup(): () => void {
  $groupsLit.set($groupsLit.get() + 1);
  let lit = true;
  return () => {
    if (!lit) return;
    lit = false;
    $groupsLit.set($groupsLit.get() - 1);
  };
}

const rowPicks = new Set<string>();
/** The user opened this row in place: it takes the light as a card picked by a click does. */
export const pickRow = (rowKey: string) => {
  leave();
  rowPicks.add(rowKey);
  $target.set(rowKey);
  $inView.set(null);
};
/** The row opened in place closed: it gives the light up. */
export const dropRow = (rowKey: string) => {
  rowPicks.delete(rowKey);
  if ($target.get() === rowKey) $target.set(null);
};
export const onRow = (target: string | null = $target.get()) =>
  target !== null && rowPicks.has(target);

/** Lights this card from elsewhere, or lands a verb said on it, and has the window bring it into
 * view. */
export const show = (cardId: string) => {
  $arrived.set(null);
  if ($unlit.get().size > 0) $unlit.set(new Set());
  $target.set(cardId);
  $inView.set({ card: cardId, by: "user" });
};

export const undoHeard = (target: string) => {
  dropUndo(heardKey(target));
  countOnScreen(target);
  $heard.set(Object.fromEntries(Object.entries($heard.get()).filter(([id]) => id !== target)));
};

export const UNDO_SEND_KINDS = new Set([
  "email.send",
  "slack.send",
  "imessage.send",
  "browser.send",
  "instantly.send",
]);

/** How long `heard` waits for Undo: outbound send approvals keep the brief grace window so a
 * misclick can be pulled back before the message goes out; other approval decisions act at once. */
export const undoFor = (heard: Heard) => {
  const reviewedCard = heard.submission?.reviewedCard;
  if (reviewedCard) {
    const isSend =
      heard.pressed && heard.verb === "approve" && UNDO_SEND_KINDS.has(reviewedCard.kind);
    return isSend ? pressedUndoMs : 0;
  }
  return heard.pressed ? pressedUndoMs : UNDO_MS;
};

const finishing = keyedTimers<string>();
let decideOffScreen: ((heard: Heard) => void) | null = null;

/** What carries out a countdown whose card isn't on screen: the window's decide. */
export const setDecideOffScreen = (decide: ((heard: Heard) => void) | null) => {
  decideOffScreen = decide;
};

/** The card left the screen with `heard` counting down: finish it when its undo runs out. A
 * revision or a figure needs its card, so only a yes or a no goes on without it. */
export const finishOffScreen = (heard: Heard, finish?: (heard: Heard) => void) => {
  if (heard.verb === "revise" || heard.verb === "value") {
    undoHeard(heard.target);
    return;
  }
  countOnScreen(heard.target);
  const left = Math.max(0, heard.at + undoFor(heard) - Date.now());
  finishing.start(heard.target, left, () => {
    if ($heard.get()[heard.target] !== heard) return;
    undoHeard(heard.target);
    (finish ?? decideOffScreen)?.(heard);
  });
};

/** The card is on screen again: it counts down `target`'s verb itself. */
export const countOnScreen = (target: string) => finishing.cancel(target);

let pressedUndoMs = UNDO_MS;
export const pressUndoMs = () => pressedUndoMs;
export const setPressUndoMs = (ms: number) => {
  pressedUndoMs = ms;
};

/** The user pressed a card's yes or no: it goes as a spoken one does (`undoFor`). */
export const press = (
  target: string,
  verb: Exclude<SpokenVerb, "revise" | "value">,
  words: string,
  edits?: CardEdits,
  reviewedCard?: ApprovalCard,
  draft?: DraftSubmission,
  allowRecipients = false,
) => {
  const submission: HeardSubmission = {
    ...(edits ? { edits } : {}),
    ...(reviewedCard ? { reviewedCard } : {}),
    ...(draft ? { draft } : {}),
    ...(allowRecipients ? { allowRecipients } : {}),
  };
  return hear({
    target,
    verb,
    words,
    at: Date.now(),
    pressed: true,
    ...(Object.keys(submission).length ? { submission } : {}),
  });
};

/** Approval-card metadata carried by an actable approval draft. */
export interface ActableApproval {
  card?: ApprovalCard;
  /** Its Not now dismisses it, not sets it aside: a card the user's own Ask first rule paused,
   * whose decline reads Not now (`paused_by_rule`). A spoken "not now" then dismisses it too. */
  notNowDismisses?: boolean;
  /** What the engine says of a spoken yes on it: an approval card's, "absent" on any other. */
  rule?: SpokenRule;
  /** Its content revision, which a question is asked of. */
  revision?: number;
}

/** What a spoken verb needs to know of a waiting card on screen before it lands. */
export interface Actable {
  /** An approval card: only a draft takes the user's own figure or a change in words. */
  draft: boolean;
  /** Approval-specific snapshot, spoken rule, revision, and dismiss behavior. */
  approval?: ActableApproval;
  /**
   * The app whose lost connection the yes acts through: a spoken yes is refused until it
   * reconnects.
   */
  waitsOn?: string;
  /**
   * Only a click approves it
   * (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md).
   */
  clickOnly: boolean;
  /** What its yes does, as its countdown says it: "Sending", "Saving routine". */
  yes: string;
  /** An approval card's yes word ("Book"): said alone, or with "it", it is the card's yes, as
   * "approve" is. */
  yesWord?: string;
  /** Whether "not now" puts it aside, as its own Not now or Dismiss does: a promise from a
   * meeting offers neither. */
  putsAside: boolean;
  /** What it is, for the chat its words go to: an approval's kind ("email.send"), or what Atlas
   * put forward ("Routine"). */
  kind: string;
  /** Its one line, as the card says it. */
  summary: string;
  /**
   * A change said to a card that isn't a draft, taken where it can be made (its chat, or the page's
   * ask); null when that can't be done now; absent, the card can't be changed by words. */
  change?: (words: string, onScreen: OnScreen) => ChangeTakenIn | null;
}

/** Where a change said to a card Atlas proposed went: its chat, or the page's ask. */
export type ChangeTakenIn = "chat" | "page";

/**
 * The waiting cards on screen now, which a spoken verb can land on, each registered while it shows;
 * a card shown twice at once stays until both go. */
export const $actable = atom<readonly string[]>([]);
const showing = new Map<string, readonly { card: Actable }[]>();

/** Registers a card while it shows; the drop it gives back takes this showing alone off, so what
 * a spoken verb knows of the card is always what a showing still on screen registered. */
export function addActable(id: string, card: Actable): () => void {
  const showingNow = { card };
  showing.set(id, [...(showing.get(id) ?? []), showingNow]);
  if (!$actable.get().includes(id)) $actable.set([...$actable.get(), id]);
  return () => {
    const left = (showing.get(id) ?? []).filter((one) => one !== showingNow);
    if (left.length > 0) {
      showing.set(id, left);
      return;
    }
    showing.delete(id);
    $actable.set($actable.get().filter((x) => x !== id));
  };
}

/** What a card on screen registered of itself, as the showing that showed last still does;
 * undefined once it no longer shows. */
export const actableCard = (id: string): Actable | undefined => showing.get(id)?.at(-1)?.card;

/** The cards on screen in the order "next" walks them: the waiting drafts newest first (as
 * `drafts` lists them), then the others in the order they showed. */
export function actableNow(
  drafts: readonly string[],
  shown: readonly string[] = $actable.get(),
): string[] {
  return [
    ...drafts.filter((id) => shown.includes(id)),
    ...shown.filter((id) => !drafts.includes(id)),
  ];
}

/** "Show me the next one": light the card after the lit one, back to the first after the last, and
 * bring it into view. */
export function lightNext(ids: readonly string[]): void {
  if (onRow()) {
    if (ids[0]) show(ids[0]);
    return;
  }
  // A chat keeps the light off every card but its next one, so that one is where "next" starts.
  const unlit = $unlit.get();
  const lit =
    litOf(
      ids.filter((id) => !unlit.has(id)),
      $target.get(),
    ) ?? litOf(ids, $target.get());
  const next = lit && ids.length > 1 ? ids[(ids.indexOf(lit) + 1) % ids.length] : undefined;
  if (next) show(next);
}

/** Which of these waiting cards is lit: the one the user aimed at, else the first (newest). */
export function litOf(ids: readonly string[], target: string | null): string | null {
  return target && ids.includes(target) ? target : (ids[0] ?? null);
}

/** The lit card on screen now: the one the user aimed at, else the newest. A hook passes what it
 * subscribes to; else the stores are read as they are. */
export const litNow = (
  drafts: readonly string[],
  shown: readonly string[] = $actable.get(),
  target: string | null = $target.get(),
  unlit: ReadonlySet<string> = $unlit.get(),
): string | null =>
  onRow(target)
    ? null
    : litOf(
        actableNow(drafts, shown).filter((id) => !unlit.has(id)),
        target,
      );

export function forgetVoice(): void {
  askingClock.cancelAll();
  finishing.cancelAll();
  $target.set(null);
  $asking.set(null);
  $needsClick.set(null);
  $unlit.set(new Set());
  $arrived.set(null);
  $held.set(null);
  $heard.set({});
  $inView.set(null);
  $aims.set(0);
  $groupsLit.set(0);
  $actable.set([]);
  rowPicks.clear();
  showing.clear();
  decideOffScreen = null;
}
