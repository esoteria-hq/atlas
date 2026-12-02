// What one waiting card is doing with the user's voice and keys: a spoken verb carried out at once
// (store/voice.ts), a click-only card's spoken yes refused, a change in words
// (card-revision.tsx), "Change it" asked, the editor open, the files taken off with ✕
// (card-files.tsx), and the user's own figure. A newer version arriving while the user has unsent
// edits keeps them until they choose (`newer`, `keepEdits`, `takeNewVersion`); a change in words
// carries those edits and the card then follows the version made over them. A waiting card on
// screen is one a spoken verb can land on (`actableOf`: what it registers of itself).
import { useStore } from "@nanostores/react";
import { useLayoutEffect, useRef, useState } from "react";
import { useOwnFigure } from "../../api/own-figure";
import { useSpokenAfterUndo } from "../../components/proposal-card";
import {
  $heard,
  type Actable,
  addActable,
  type Heard,
  type SpokenVerb,
  spokenOf,
  undoHeard,
} from "../../store/voice";
import type { ApprovalCard, ApprovalEdits, DecisionBy } from "../../../contract/generated";
import type { Decide } from "./ApprovalCardView";
import { setAside } from "../../../shared/card-outcome";
import { doing } from "./card-outcome";
import { type LostApp, useLostApp } from "./lost-app";
import {
  clearSubmittedDraft,
  draftSubmission,
  rebaseDraft,
  saveDraftFiles,
} from "../../store/card-drafts";
import { useRevision } from "./card-revision";
import { spokenRuleOf } from "../../../shared/spoken-rule";

/** Whether a spoken verb can land on the card: it waits on the user's yes and isn't set aside. A
 * card that failed or closed takes keys only, wherever it shows (its open view or its line). */
export const takesVoice = (card: ApprovalCard): boolean =>
  card.status === "pending" && !setAside(card);

/** A waiting approval card as a spoken verb sees it: a draft, click-only as the engine says, its
 * yes word ("Book"), said under way as every countdown says it ("Booking", "Saying maybe",
 * "Cancelling meeting"), whether its Not now dismisses it (one the user's own rule paused), and
 * its kind and summary as the engine says. */
export function actableOf(card: ApprovalCard): Actable {
  const yes = card.yes_word;
  return {
    draft: true,
    reviewedCard: card,
    clickOnly: card.click_only,
    yesWord: yes,
    yes: doing(card),
    putsAside: true,
    notNowDismisses: !!card.paused_by_rule,
    kind: card.kind,
    summary: card.summary,
    // What the engine says of a spoken yes here (V7, Q-R12): "absent" until it holds the count.
    rule: spokenRuleOf(card),
    revision: card.content_revision ?? 1,
  };
}

/** A waiting card whose yes acts through a lost connection, wherever it shows: the app to
 * reconnect first, else null. Its yes can only be refused, so it is never printed or heard. */
export function useHeldBy(card: ApprovalCard | null): LostApp | null {
  const lost = useLostApp(card);
  return card && card.status === "pending" && lost?.fix === "Reconnect" ? lost : null;
}

/** A held card off a chat (R76): Reconnect is its main key in place of its yes, which is never
 * drawn. A chat's cards keep Grok Bot's keys as they are, its Connect card under the message
 * asking for the app (V18). */
export function useWaitsOn(card: ApprovalCard | null): LostApp | null {
  const held = useHeldBy(card);
  return card?.place !== "chat" ? held : null;
}

/** What the card registers of itself, a yes it cannot give left out (R76). */
export function useActableOf(card: ApprovalCard): Actable;
export function useActableOf(card: ApprovalCard | null): Actable | null;
export function useActableOf(card: ApprovalCard | null): Actable | null {
  const waits = useHeldBy(card)?.app.name;
  if (!card) return null;
  const actable = actableOf(card);
  // Its yes word stays known, so a spoken "Post" is read as the yes and refused, never taken
  // for words to Atlas.
  return waits ? { ...actable, clickOnly: true, waitsOn: waits } : actable;
}

/** `editsNow` reads the user's unsent edits as their keys would send them, which a change in words
 * carries. */
export function useCardVoice(
  currentCard: ApprovalCard,
  onDecide: Decide,
  editsNow?: { readonly current: () => ApprovalEdits | undefined },
) {
  const heard = useStore($heard)[currentCard.id];
  const [restored] = useState(() => draftSubmission({ id: currentCard.id }));
  const draft = useRef(restored);
  const draftOwner = {
    current: () => draft.current,
    saved: (next: typeof draft.current) => {
      draft.current = next;
    },
  };
  const [editingCard, setEditingCard] = useState<ApprovalCard | null>(() => {
    const saved = restored.snapshot;
    return saved && saved.fields !== null
      ? { ...currentCard, content_revision: saved.revision }
      : null;
  });
  const [fileCard, setFileCard] = useState<ApprovalCard | null>(() => {
    const saved = restored.snapshot;
    return saved?.files.length ? { ...currentCard, content_revision: saved.revision } : null;
  });
  const editing = editingCard !== null;
  const setEditing = (open: boolean) => setEditingCard(open ? currentCard : null);
  const card =
    currentCard.status === "pending"
      ? (heard?.reviewedCard ?? editingCard ?? fileCard ?? currentCard)
      : currentCard;
  // The positions of the files the rep took off this send; they go as an edit only with a press.
  const [takenOff, setTakenOff] = useState<readonly number[]>(() => restored.snapshot?.files ?? []);
  // A change in words made over the user's edits: their draft is in that version, which the card
  // follows once it arrives (`adopting`, its revision).
  const [adopting, setAdopting] = useState<number | null>(null);
  const onRevised = (revised: ApprovalCard, overEdits: boolean) => {
    if (!overEdits) return;
    clearSubmittedDraft({ id: revised.id, draft: draft.current });
    draft.current = { ...draft.current, snapshot: null };
    setAdopting(revised.content_revision ?? 1);
  };
  const currentRevision = currentCard.content_revision ?? 1;
  if (adopting !== null && currentRevision >= adopting) {
    setAdopting(null);
    setEditingCard(null);
    setFileCard(null);
    setTakenOff([]);
  }
  // A change in the rep's words: Atlas rewrites the draft (approval.revise), the card still waits.
  const {
    revision,
    revise: reviseAsShown,
    undo,
    forget,
  } = useRevision(card.id, card.content_revision ?? 1, onRevised);
  // A newer version arrived while the user's unsent edits hold the card: theirs stay until they
  // choose (not one made over their edits, which the card is about to follow).
  const held = editingCard ?? fileCard;
  const newer =
    currentCard.status === "pending" &&
    held !== null &&
    currentRevision > (held.content_revision ?? 1) &&
    adopting === null &&
    !revision?.working;
  // "Change it" clicked: the rep types the change they'd say.
  const [asking, setAsking] = useState(false);
  const waiting = takesVoice(card);
  // A spoken yes on a click-only card is never carried out: the card says it needs a click until
  // the rep presses a key or says something else.
  const spokenYes = waiting && !!heard && heard.verb === "approve" && !heard.pressed;
  const refused = spokenYes && card.click_only;
  // A spoken yes while the rep edits the card (its fields, or its files taken off), or while
  // Atlas rewrites it, would send a version they aren't looking at: it waits for their edits
  // (pressed) instead.
  const edited = editing || takenOff.length > 0;
  // A change in words carries the user's unsent edits: Atlas rewrites what they see.
  const reviseOverEdits = (words: string, spoken: boolean) =>
    reviseAsShown?.(words, spoken, edited ? editsNow?.current() : undefined);
  const revise = reviseAsShown ? reviseOverEdits : null;
  const midChange = spokenYes && !refused && (edited || !!revision?.working);
  const unavailable = heard?.verb === "approve" && !!currentCard.review_problem;
  useLayoutEffect(() => {
    if (unavailable) undoHeard(currentCard.id);
  }, [unavailable, currentCard.id]);
  const spoken = waiting && heard && !refused && !midChange && !unavailable ? heard : null;
  const own = useOwnFigure(card.id);
  const sayFigure = own.say;
  useSpokenAfterUndo(spoken, (verb: SpokenVerb, by: DecisionBy, heard: Heard) => {
    if (verb === "value") {
      if (heard.figure)
        sayFigure({
          amount_cents: Math.round(heard.figure.amount * 100),
          ...(heard.figure.currency ? { currency: heard.figure.currency } : {}),
          ...(heard.figure.book ? { book: heard.figure.book } : {}),
        });
      return;
    }
    if (verb !== "revise") {
      forget();
      onDecide(
        card.id,
        verb,
        by,
        heard.edits,
        heard.reviewedCard?.content_revision ?? 1,
        undefined,
        heard.draft,
        heard.allowRecipients,
        spokenOf(heard),
      );
      return;
    }
    if (revise) revise(heard.change ?? heard.words, by === "spoken");
    else setEditing(true);
  });
  const actable = useActableOf(card);
  // Registered before the first paint, so the lit card shows lit as it appears.
  useLayoutEffect(() => {
    if (waiting) return addActable(card.id, actable);
  }, [waiting, card.id, actable]);
  // The hint's change in words: shorter words, or any change typed in.
  const shortens = !!(card.email || card.slack || card.note || card.text_message);
  const changeHint = () => {
    if (!revise) setEditing(true);
    else if (shortens) revise("Make it shorter", false);
    else setAsking(true);
  };
  return {
    reviewedCard: card,
    draft: draftOwner.current,
    draftOwner,
    discardDraft: () => {
      clearSubmittedDraft({ id: currentCard.id, draft: draft.current });
      draft.current = { ...draft.current, snapshot: null };
    },
    editing,
    setEditing,
    // The rep's edits wait for a press: the editor is open or files are taken off.
    edited,
    takenOff,
    resetFiles: () => {
      setTakenOff([]);
      setFileCard(null);
    },
    takeOff: (position: number) => {
      const files = [...takenOff, position];
      setFileCard(card);
      draft.current = saveDraftFiles({
        id: card.id,
        revision: card.content_revision ?? 1,
        files,
        draft: draft.current,
      });
      setTakenOff(files);
    },
    revision,
    revise,
    undo,
    forget,
    // A newer version arrived over the user's unsent edits: they keep theirs, bound to it, or take
    // it, their edits gone.
    newer,
    keepEdits: () => {
      draft.current = rebaseDraft({
        id: currentCard.id,
        revision: currentRevision,
        draft: draft.current,
      });
      if (editingCard) setEditingCard(currentCard);
      if (fileCard) setFileCard(currentCard);
    },
    takeNewVersion: () => {
      clearSubmittedDraft({ id: currentCard.id, draft: draft.current });
      draft.current = { ...draft.current, snapshot: null };
      setEditingCard(null);
      setFileCard(null);
      setTakenOff([]);
    },
    asking,
    setAsking,
    spoken,
    refused,
    midChange,
    own,
    shortens,
    changeHint,
    // Nothing is decided while Atlas rewrites the card or the rep says what to change.
    settled: !revision?.working && !asking,
  };
}
