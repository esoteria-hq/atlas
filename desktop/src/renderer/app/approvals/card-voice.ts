// What one waiting card is doing with the user's voice and keys.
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

export const takesVoice = (card: ApprovalCard): boolean =>
  card.status === "pending" && !setAside(card);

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
    rule: spokenRuleOf(card),
    revision: card.content_revision ?? 1,
  };
}

/** The app to reconnect before the card's yes can go, else null. */
export function useHeldBy(card: ApprovalCard | null): LostApp | null {
  const lost = useLostApp(card);
  return card && card.status === "pending" && lost?.fix === "Reconnect" ? lost : null;
}

export function useWaitsOn(card: ApprovalCard | null): LostApp | null {
  const held = useHeldBy(card);
  return card?.place !== "chat" ? held : null;
}

export function useActableOf(card: ApprovalCard): Actable;
export function useActableOf(card: ApprovalCard | null): Actable | null;
export function useActableOf(card: ApprovalCard | null): Actable | null {
  const waits = useHeldBy(card)?.app.name;
  if (!card) return null;
  const actable = actableOf(card);
  return waits ? { ...actable, clickOnly: true, waitsOn: waits } : actable;
}

/** `editsNow` reads the user's unsent edits as their keys would send them. */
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
  const [takenOff, setTakenOff] = useState<readonly number[]>(() => restored.snapshot?.files ?? []);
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
  const {
    revision,
    revise: reviseAsShown,
    undo,
    forget,
  } = useRevision(card.id, card.content_revision ?? 1, onRevised);
  const held = editingCard ?? fileCard;
  const newer =
    currentCard.status === "pending" &&
    held !== null &&
    currentRevision > (held.content_revision ?? 1) &&
    adopting === null &&
    !revision?.working;
  const [asking, setAsking] = useState(false);
  const waiting = takesVoice(card);
  const spokenYes = waiting && !!heard && heard.verb === "approve" && !heard.pressed;
  const refused = spokenYes && card.click_only;
  const edited = editing || takenOff.length > 0;
  const reviseOverEdits = (words: string, spoken: boolean) =>
    reviseAsShown?.(words, spoken, edited ? editsNow?.current() : undefined);
  const revise = reviseAsShown ? reviseOverEdits : null;
  const midChange = spokenYes && !refused && (edited || !!revision?.working);
  const unavailable = heard?.verb === "approve" && !!currentCard.review_problem;
  const heardRevision = heard?.reviewedCard?.content_revision ?? 1;
  // The rewrite's answer can reach the card before the card's new version does.
  const outdated =
    spokenYes &&
    (heardRevision < currentRevision || heardRevision < (revision?.appliedRevision ?? 0));
  useLayoutEffect(() => {
    if (unavailable || outdated) undoHeard(currentCard.id);
  }, [unavailable, outdated, currentCard.id]);
  const spoken =
    waiting && heard && !refused && !midChange && !unavailable && !outdated ? heard : null;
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
    settled: !revision?.working && !asking,
  };
}
