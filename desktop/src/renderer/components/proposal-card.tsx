// The card for what Atlas proposes that isn't an approval card: a routine, a suggestion, a promise.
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
import type { IconName } from "./icon";
import { type Sayable, UndoBar } from "./say";
import { after } from "../lib/timers";

/** What Atlas heard for this card, carried out after the undo: "Heard “add it”. Saving in 4 s". */
export function SpokenBar({
  heard,
  doing,
  onUndo,
  undoLabel,
  inFoot = false,
}: {
  heard: Heard;
  /** Over the card's keys, its Undo where the yes was. */
  inFoot?: boolean | undefined;
  doing: string;
  /** A wait kept by the caller, not the voice store: its Undo. */
  onUndo?: (() => void) | undefined;
  /** What ⌘Z's menu calls that Undo ("Send invite"); the voice store names its own. */
  undoLabel?: string | undefined;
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
      inFoot={inFoot}
    />
  );
}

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

/**
 * Carries out a spoken or pressed verb for this card once its undo has run out; a revision opens at
 * once.
 */
export function useSpokenAfterUndo(
  heard: Heard | null,
  run: (verb: SpokenVerb, by: DecisionBy, heard: Heard) => void,
  offScreen?: (heard: Heard) => void,
) {
  const runRef = useRef(run);
  const offScreenRef = useRef(offScreen);
  useEffect(() => {
    runRef.current = run;
    offScreenRef.current = offScreen;
  });
  const hasOffScreen = offScreen !== undefined;
  useEffect(() => {
    if (!heard) return;
    const by = heard.pressed ? "pressed" : "spoken";
    if (heard.verb === "revise") {
      runRef.current("revise", by, heard);
      undoHeard(heard.target);
      return;
    }
    countOnScreen(heard.target);
    const wait = after(Math.max(0, heard.at + undoFor(heard) - Date.now()), () => {
      undoHeard(heard.target);
      runRef.current(heard.verb, by, heard);
    });
    const finish = hasOffScreen ? (done: Heard) => offScreenRef.current?.(done) : undefined;
    return () => {
      wait();
      if ($heard.get()[heard.target] === heard) finishOffScreen(heard, finish);
    };
  }, [heard, hasOffScreen]);
}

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
  onChangeSaid?: ((words: string, onScreen: OnScreen) => ChangeTakenIn | null) | undefined;
}) {
  const litCard = useLitCard();
  const lit = waiting && litCard === id;
  const mine = useStore($heard)[id];
  const heard = waiting && mine && mine.verb !== "value" ? mine : null;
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
  kind: string;
  meta?: ReactNode | undefined;
  title: ReactNode;
  /** What Atlas saw that made it offer this, in one line. */
  why?: ReactNode | undefined;
  /** Still for the user to rule on; once ruled, the card just says what happened (`status`). */
  waiting: boolean;
  /** Lit as it appears (a card Atlas just made in the chat). */
  aimOnShow?: boolean | undefined;
  /** The words that work while it's lit, each also a click. */
  say: readonly Sayable[];
  keys: ReactNode;
  /** What a spoken yes does, for the undo bar: "Saving routine". */
  doing: string;
  onVerb: (verb: SpokenVerb) => void;
  /** Whether "not now" puts it aside (Actable.putsAside); false refuses a spoken one. */
  putsAside?: boolean | undefined;
  /** Its yes word ("Save routine"): said, it is the card's yes (Actable.yesWord). */
  yesWord?: string | undefined;
  /** A change said to it (Actable.change); without one, a spoken change is refused. */
  onChangeSaid?: ((words: string, onScreen: OnScreen) => ChangeTakenIn | null) | undefined;
  status?: ReactNode | undefined;
  /** Where the work that proposed it came from, outside a chat. */
  from?: CardFrom | null | undefined;
  /** Its money or Answer tag (`app/approvals/CategoryTag.tsx`), when it carries one. */
  tag?: ReactNode | undefined;
  children?: ReactNode | undefined;
}) {
  const summary = typeof title === "string" ? title : kind;
  const { lit, heard } = useOnScreen({
    id,
    waiting,
    aimOnShow,
    actable: {
      yes: doing,
      ...(yesWord !== undefined ? { yesWord } : {}),
      putsAside,
      kind,
      summary,
    },
    onVerb,
    onChangeSaid,
  });
  return (
    <CardFrame id={id} label={summary} lit={lit} aimable={waiting}>
      <CardHead icon={icon} kind={kind} from={from} meta={meta} tag={tag} />
      {why && <p className="m-0 text-faint text-ink-2">{why}</p>}
      <CardHeading>{title}</CardHeading>
      {children}
      {heard && <SpokenBar heard={heard} doing={doing} />}
      {waiting && !heard && (
        <CardFoot say={say} lit={lit} card={id}>
          {keys}
        </CardFoot>
      )}
      {!waiting && status && <div className="flex">{status}</div>}
    </CardFrame>
  );
}
