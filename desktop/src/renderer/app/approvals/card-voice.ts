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
import type { Decide } from "./decide-context";
import { setAside } from "../../../shared/card-outcome";
import { doing } from "./card-outcome";
import { type LostApp, useLostApp } from "./lost-app";
import {
  clearSubmittedDraft,
  type KeptOver,
  draftSubmission,
  saveDraftFiles,
} from "../../store/card-drafts";
import { useRevision } from "./card-revision";
import { fileKeys, positionsOf } from "./card-files";
import { spokenRuleOf } from "../../../shared/spoken-rule";

export const takesVoice = (card: ApprovalCard): boolean =>
  card.status === "pending" && !setAside(card);

export function actableOf(card: ApprovalCard): Actable {
  const yes = card.yes_word;
  return {
    draft: true,
    approval: {
      card,
      notNowDismisses: !!card.paused_by_rule,
      rule: spokenRuleOf(card),
      revision: card.content_revision ?? 1,
    },
    clickOnly: card.click_only,
    yesWord: yes,
    yes: doing(card),
    putsAside: true,
    kind: card.kind,
    summary: card.summary,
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
  const currentRevision = currentCard.content_revision ?? 1;
  const [restored] = useState(() =>
    draftSubmission({ id: currentCard.id, revision: currentRevision }),
  );
  const draft = useRef(restored);
  const draftOwner = {
    current: () => draft.current,
    saved: (next: typeof draft.current) => {
      draft.current = next;
    },
  };
  const [editing, setEditing] = useState(() => {
    const saved = restored.snapshot;
    return (saved?.kind === "changed" ? saved.changed : (saved?.fields ?? null)) !== null;
  });
  const [off, setOff] = useState<readonly string[]>(() => {
    const saved = restored.snapshot;
    if (saved?.kind !== "earlier") return saved?.off ?? [];
    const keys = fileKeys(currentCard);
    return saved.files.flatMap((position) => keys[position] ?? []);
  });
  const [keptOver, setKeptOver] = useState<KeptOver | null>(null);
  const [revisingFrom, setRevisingFrom] = useState<ApprovalCard | null>(null);
  const [fresh, setFresh] = useState(0);
  const [adopting, setAdopting] = useState<number | null>(null);
  const onRevised = (revised: ApprovalCard, overEdits: boolean) => {
    if (!overEdits) return;
    clearSubmittedDraft({ id: revised.id, draft: draft.current });
    draft.current = { ...draft.current, snapshot: null };
    setAdopting(revised.content_revision ?? 1);
  };
  const {
    revision,
    revise: reviseAsShown,
    undo,
    forget,
  } = useRevision(
    currentCard.id,
    (heard?.submission?.reviewedCard ?? currentCard).content_revision ?? 1,
    onRevised,
  );
  if (adopting !== null && currentRevision >= adopting) {
    setAdopting(null);
    setEditing(false);
    setOff([]);
    setKeptOver(null);
    setRevisingFrom(null);
    setFresh(fresh + 1);
  }
  const rewriting = !!revision?.working || adopting !== null;
  const card =
    currentCard.status === "pending"
      ? (heard?.submission?.reviewedCard ?? (rewriting ? revisingFrom : null) ?? currentCard)
      : currentCard;
  const takenOff = positionsOf(card, off);
  const edited = editing || takenOff.length > 0;
  if (keptOver !== null && !edited) setKeptOver(null);
  const [asking, setAsking] = useState(false);
  const waiting = takesVoice(card);
  const spokenYes = waiting && !!heard && heard.verb === "approve" && !heard.pressed;
  const refused = spokenYes && card.click_only;
  const reviseOverEdits = (words: string, spoken: boolean) => {
    setRevisingFrom(edited ? card : null);
    reviseAsShown?.(words, spoken, edited ? editsNow?.current() : undefined);
  };
  const revise = reviseAsShown ? reviseOverEdits : null;
  const midChange = spokenYes && !refused && (edited || !!revision?.working);
  const unavailable = heard?.verb === "approve" && !!currentCard.review_problem;
  const heardRevision = heard?.submission?.reviewedCard?.content_revision ?? 1;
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
      const figure = heard.detail?.figure;
      if (figure === null) sayFigure({ amount_cents: null });
      else if (figure)
        sayFigure({
          amount_cents: Math.round(figure.amount * 100),
          ...(figure.currency ? { currency: figure.currency } : {}),
          ...(figure.book ? { book: figure.book } : {}),
        });
      return;
    }
    if (verb !== "revise") {
      forget();
      onDecide(
        card.id,
        verb,
        by,
        heard.submission?.edits,
        heard.submission?.reviewedCard?.content_revision ?? 1,
        undefined,
        heard.submission?.draft,
        heard.submission?.allowRecipients,
        spokenOf(heard),
      );
      return;
    }
    if (revise) revise(heard.detail?.change ?? heard.words, by === "spoken");
    else setEditing(true);
  });
  const actable = useActableOf(card);
  // Registered before the first paint, so the lit card shows lit as it appears.
  useLayoutEffect(() => {
    if (waiting) return addActable(card.id, actable);
    return undefined;
  }, [waiting, card.id, actable]);
  const shortens =
    card.body.kind === "email.send" ||
    card.body.kind === "slack.send" ||
    card.body.kind === "notes.append" ||
    card.body.kind === "imessage.send";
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
    off,
    resetFiles: () => setOff([]),
    takeOff: (position: number) => {
      const key = fileKeys(card)[position];
      if (key === undefined) return;
      const next = [...off, key];
      draft.current = saveDraftFiles({
        id: card.id,
        revision: card.content_revision ?? 1,
        off: next,
        draft: draft.current,
      });
      setOff(next);
    },
    revision,
    revise,
    undo,
    forget,
    /** What the open editor kept when Atlas's newer version took the place of the one under it. */
    keptOver,
    onKeptOver: setKeptOver,
    /** Changes when the editor must start again from the card as it is. */
    fresh,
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
