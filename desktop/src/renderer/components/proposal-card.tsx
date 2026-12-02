// The card for what Atlas proposes that isn't an approval card: a routine (or a change to one), a
// suggestion, a promise from a meeting, in the frame every card wears (card-frame.tsx). Every one works the same way. The card Atlas would act on wears the dot light
// and leads with the words to say; a spoken "approve" or "not now" lands on it after the undo; its
// keys are the quiet fallback. The approval card (ApprovalCardView) shares the spoken half from
// here.
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useLayoutEffect, useRef } from "react";
import type { DecisionBy, OnScreen } from "../../contract/generated";
import { useLitCard } from "../store/lit-card";
import { dropUndo, pushUndo } from "../store/undo";
import {
  $heard,
  type Actable,
  addActable,
  aim,
  type ChangeTakenIn,
  finishOffScreen,
  type Heard,
  type SpokenVerb,
  countOnScreen,
  undoFor,
  undoHeard,
} from "../store/voice";
import { CardFoot, CardFrame, CardHead, CardHeading, type CardFrom } from "./card-frame";
import { Icon, type IconName } from "./icon";
import { type Sayable, UndoBar } from "./say";
import { after } from "../lib/timers";

/** What Atlas heard for this card, carried out after the undo: "Heard “add it”. Saving in 4 s".
 * `doing` says what a yes or a figure does ("Sending", "Setting it to $30,000"); a no is
 * "Dismissing", a change opens the editor. */
export function SpokenBar({
  heard,
  doing,
  onUndo,
  undoLabel,
}: {
  heard: Heard;
  doing: string;
  /** A wait kept by the caller, not the voice store: its Undo. */
  onUndo?: () => void;
  /** What ⌘Z's menu calls that Undo ("Send invite"); the voice store names its own. */
  undoLabel?: string;
}) {
  useUndoWhileShown(heard, onUndo && undoLabel ? { label: undoLabel, run: onUndo } : null);
  const what =
    heard.verb === "approve" || heard.verb === "value"
      ? doing
      : heard.verb === "not_now"
        ? "Setting it aside"
        : heard.verb === "dismiss"
          ? "Dismissing"
          : "Opening it to edit";
  return (
    <UndoBar
      said={heard.pressed ? null : heard.words}
      doing={what}
      at={heard.at}
      wait={heard.verb === "revise" ? null : undoFor(heard)}
      onUndo={onUndo ?? (() => undoHeard(heard.target))}
    />
  );
}

/** A caller's own wait puts its Undo on ⌘Z's stack while its bar shows (the voice store's waits
 * push their own, `store/voice.ts`). */
function useUndoWhileShown(heard: Heard, undo: { label: string; run: () => void } | null) {
  const run = useRef(undo?.run);
  useEffect(() => {
    run.current = undo?.run;
  });
  const label = undo?.label;
  useEffect(() => {
    if (!label) return;
    const key = pushUndo({
      label,
      until: heard.at + undoFor(heard),
      undo: () => run.current?.(),
    });
    return () => dropUndo(key);
  }, [heard, label]);
}

/** Carries out a spoken or pressed verb for this card once its undo has run out (a revision
 * opens at once), saying which it was. */
export function useSpokenAfterUndo(
  heard: Heard | null,
  run: (verb: SpokenVerb, by: DecisionBy, heard: Heard) => void,
  offScreen?: (heard: Heard) => void,
) {
  useEffect(() => {
    if (!heard) return;
    const by = heard.pressed ? "pressed" : "spoken";
    if (heard.verb === "revise") {
      run("revise", by, heard);
      undoHeard(heard.target);
      return;
    }
    countOnScreen(heard.target);
    const wait = after(Math.max(0, heard.at + undoFor(heard) - Date.now()), () => {
      undoHeard(heard.target);
      run(heard.verb, by, heard);
    });
    return () => {
      wait();
      // Leaving the screen with its countdown still running: the store finishes it on time.
      if ($heard.get()[heard.target] === heard) finishOffScreen(heard, offScreen);
    };
  }, [heard, run, offScreen]);
}

/** A waiting card Atlas put forward, on screen: registered for a spoken verb (store/voice.ts)
 * before the first paint, so it shows lit as it appears; lit once as it shows when `aimOnShow`, so
 * what it says changing never takes the light from a card the rep lit; and a verb heard for it
 * carried out after its Undo. Whether it is lit, and the verb waiting out its Undo. */
function useOnScreen({
  id,
  waiting,
  aimOnShow,
  actable,
  onVerb,
  onChangeSaid,
}: {
  id: string;
  waiting: boolean;
  aimOnShow: boolean;
  actable: Pick<Actable, "yes" | "yesWord" | "putsAside" | "kind" | "summary">;
  onVerb: (verb: SpokenVerb) => void;
  onChangeSaid?: (words: string, onScreen: OnScreen) => ChangeTakenIn | null;
}) {
  const litCard = useLitCard();
  const lit = waiting && litCard === id;
  const mine = useStore($heard)[id];
  // A figure is a draft's alone (approval.value); a proposal or a suggestion never takes one.
  const heard = waiting && mine && mine.verb !== "value" ? mine : null;
  // A yes whose card left the screen mid-Undo is still this card's to carry out: the window's
  // decide is an approval card's, and the engine knows no proposal by its id.
  const verb = useRef(onVerb);
  useEffect(() => {
    verb.current = onVerb;
  });
  const offScreen = (heard: Heard) => verb.current(heard.verb);
  useSpokenAfterUndo(heard, onVerb, offScreen);
  const changeSaid = useRef(onChangeSaid);
  useEffect(() => {
    changeSaid.current = onChangeSaid;
  });
  const changes = !!onChangeSaid;
  const { yes, yesWord, putsAside, kind, summary } = actable;
  useLayoutEffect(() => {
    if (!waiting) return;
    return addActable(id, {
      draft: false,
      clickOnly: false,
      yes,
      ...(yesWord && { yesWord }),
      putsAside,
      kind,
      summary,
      ...(changes && {
        change: (words, onScreen) => changeSaid.current?.(words, onScreen) ?? null,
      }),
    });
  }, [id, waiting, yes, yesWord, putsAside, kind, summary, changes]);
  useLayoutEffect(() => {
    if (waiting && aimOnShow) aim(id);
  }, [id, waiting, aimOnShow]);
  return { lit, heard };
}

/** A proposal or suggestion from Atlas, in the card every proactive thing wears. */
export function ProposalCard({
  id,
  icon,
  kind,
  meta,
  title,
  why,
  waiting,
  aimOnShow = false,
  say,
  keys,
  doing,
  onVerb,
  putsAside = true,
  yesWord,
  onChangeSaid,
  status,
  from,
  tag,
  children,
}: {
  /** Its id for the voice layer: what "this" means while it's lit. */
  id: string;
  icon: IconName;
  /** "Routine", "Suggestion". */
  kind: string;
  /** After the kind: when, where from. */
  meta?: ReactNode;
  title: ReactNode;
  /** What Atlas saw that made it offer this, in one line. */
  why?: ReactNode;
  /** Still for the rep to rule on; once ruled, the card just says what happened (`status`). */
  waiting: boolean;
  /** Lit as it appears (a card Atlas just made in the chat). */
  aimOnShow?: boolean;
  /** The words that work while it's lit, each also a click. */
  say: readonly Sayable[];
  /** The quiet keys that do the same. */
  keys: ReactNode;
  /** What a spoken yes does, for the undo bar: "Saving routine". */
  doing: string;
  /** A spoken verb, after its undo. */
  onVerb: (verb: SpokenVerb) => void;
  /** Whether "not now" puts it aside (Actable.putsAside); false refuses a spoken one. */
  putsAside?: boolean;
  /** Its yes word ("Save routine"): said, it is the card's yes (Actable.yesWord). */
  yesWord?: string;
  /** A change said to it (Actable.change); without one, a spoken change is refused. */
  onChangeSaid?: (words: string, onScreen: OnScreen) => ChangeTakenIn | null;
  status?: ReactNode;
  /** Where the work that proposed it came from, outside a chat. */
  from?: CardFrom | null;
  /** Its Grow/Save/Answer tag (`app/approvals/CategoryTag.tsx`), when it carries one. */
  tag?: ReactNode;
  children?: ReactNode;
}) {
  const summary = typeof title === "string" ? title : kind;
  const { lit, heard } = useOnScreen({
    id,
    waiting,
    aimOnShow,
    actable: { yes: doing, yesWord, putsAside, kind, summary },
    onVerb,
    onChangeSaid,
  });
  return (
    <CardFrame id={id} label={summary} lit={lit} aimable={waiting}>
      <CardHead icon={icon} kind={kind} from={from} meta={meta} tag={tag} />
      {why && (
        <p className="m-0 flex items-start gap-2 text-faint text-ink-2">
          <Icon name="eye" size="s" className="mt-px flex-none" />
          <span>{why}</span>
        </p>
      )}
      <CardHeading>{title}</CardHeading>
      {children}
      {heard && <SpokenBar heard={heard} doing={doing} />}
      {waiting && !heard && (
        <CardFoot say={say} lit={lit} card={id}>
          {keys}
        </CardFoot>
      )}
      {/* A row of its own, so a chip keeps to its words' width in the card's stretching column. */}
      {!waiting && status && <div className="flex">{status}</div>}
    </CardFrame>
  );
}
