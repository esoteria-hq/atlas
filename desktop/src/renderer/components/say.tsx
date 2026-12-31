// What the user can say: their Compose key and the words that work right here, each also a key.
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { useComposeKey } from "../lib/compose-key";
import { cn } from "../lib/utils";
import {
  $saying,
  hidePhrases,
  phraseOf,
  type SaidAs,
  type Saying,
  showPhrases,
  undoSaying,
} from "../store/say";
import { UNDO_MS } from "../store/voice";
import { Icon } from "./icon";
import { Button } from "./ui/button";
import { Keycap } from "./ui/keycap";
import { after } from "../lib/timers";

export function ComposeKeycaps() {
  return (
    <>
      {useComposeKey()?.caps.map((cap) => (
        <Keycap key={cap}>{cap}</Keycap>
      ))}
    </>
  );
}

export interface Sayable extends SaidAs {
  /** The words, as said: "Approve". */
  words: string;
  /** What saying them does, when clicked instead. Without one, the phrase is only shown. */
  run?: () => void;
  /** Words whose click only starts them, opening where to type them: said, they are the user's own
   * words, so they are no say phrase. */
  example?: boolean;
}

/** Puts these phrases in the say registry while they show, as `card`'s own words when given, and
 * gives back the spoken changes of theirs waiting out their Undo. They are registered again only
 * when what they say changes; said, each runs its click as it is at the time. */
export function useSaid(phrases: readonly Sayable[], card?: string): readonly Saying[] {
  const owner = useId();
  const latest = useRef(phrases);
  useEffect(() => {
    latest.current = phrases;
  });
  const shape = JSON.stringify(phrases.filter(isSaid).map((one) => [declared(one), !!one.spoken]));
  useEffect(() => {
    const now = (words: string) => latest.current.find((one) => one.words === words);
    showPhrases(
      owner,
      latest.current.filter(isSaid).map((phrase) =>
        phraseOf(
          owner,
          {
            ...declared(phrase),
            run: () => {
              now(phrase.words)?.run?.();
            },
            ...(phrase.spoken
              ? {
                  spoken: (follow) => {
                    now(phrase.words)?.spoken?.(follow);
                  },
                }
              : {}),
          },
          card,
        ),
      ),
    );
    return () => void hidePhrases(owner);
  }, [owner, shape, card]);
  return useStore($saying).filter((saying) => saying.owner === owner);
}

const isSaid = (phrase: Sayable) => !!phrase.run && !phrase.example;

const declared = ({ words, effect, doing, clickOnly, whole }: Sayable) => ({
  words,
  ...(effect !== undefined ? { effect } : {}),
  ...(doing !== undefined ? { doing } : {}),
  ...(clickOnly !== undefined ? { clickOnly } : {}),
  ...(whole !== undefined ? { whole } : {}),
});

/** The undo bar's look, a spoken change's and a card's: "Heard “do it”. Handing it to Atlas in
 * 4 s", with Undo. No `said` for a pressed one; no `wait` when nothing counts down. */
export function UndoBar({
  said,
  doing,
  at,
  wait,
  onUndo,
  inFoot = false,
}: {
  /** Drawn over a card's keys, in their room, its Undo at their right end. */
  inFoot?: boolean | undefined;
  said: string | null;
  doing: string;
  at: number;
  wait: number | null;
  onUndo: () => void;
}) {
  const [now, setNow] = useState(() => Math.max(at, Date.now()));
  const end = wait === null ? null : at + wait;
  useEffect(() => {
    if (end === null) return;
    const remaining = end - Date.now();
    if (remaining <= 0) return;
    return after(remaining % 1000 || 1000, () => setNow(Date.now()));
  }, [end, now]);
  const left = end === null ? null : Math.max(0, Math.ceil((end - now) / 1000));
  return (
    <div
      role="status"
      className={cn(
        "flex items-center gap-3 text-meta text-ink",
        inFoot
          ? "absolute right-0 bottom-0 h-9 max-w-full"
          : "rounded-[10px] bg-paper px-3.5 py-2.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
      )}
    >
      <span className={cn("min-w-0", said !== null && "flex-1", inFoot && "truncate")}>
        {said !== null && (
          <>
            <span className="text-ink-3">Heard </span>“{said.replace(/[.,;:!]+$/, "")}”.{" "}
          </>
        )}
        <b className="font-medium">
          {doing}
          {left !== null ? ` in ${left} s` : ""}
        </b>
      </span>
      <Button
        size={inFoot ? "default" : "sm"}
        variant={inFoot ? "quiet" : "plain"}
        onClick={onUndo}
      >
        Undo
      </Button>
    </div>
  );
}

/** The spoken changes of a place's phrases waiting out their Undo, in the phrases' place. */
export function SayingBars({
  waiting,
  className,
}: {
  waiting: readonly Saying[];
  className?: string | undefined;
}) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      {waiting.map((saying) => (
        <UndoBar
          key={saying.key}
          said={saying.said}
          doing={saying.doing}
          at={saying.at}
          wait={UNDO_MS}
          onUndo={() => undoSaying(saying.key)}
        />
      ))}
    </div>
  );
}

/** "Hold ⌥ Space and say “Approve” or “Not now”", the one grammar every hint keeps. `lead`: words
 * before the key. `unseen`: keeps its room but shows nothing and can't be reached or said. `card`:
 * the card these are the words of. */
export function SayHint({
  say,
  lead,
  tail,
  className,
  unseen = false,
  card,
}: {
  say: readonly Sayable[];
  lead?: string | undefined;
  tail?: ReactNode | undefined;
  className?: string | undefined;
  unseen?: boolean | undefined;
  card?: string | undefined;
}) {
  const key = useComposeKey();
  const waiting = useSaid(unseen ? [] : say, card);
  if (waiting.length > 0) return <SayingBars waiting={waiting} className={className} />;
  return (
    <p
      aria-hidden={unseen || undefined}
      inert={unseen || undefined}
      className={cn(
        "m-0 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-meta text-ink-3",
        unseen && "invisible",
        className,
      )}
    >
      {key ? (
        <>
          <Icon name="mic" size="s" className="-mr-0.5 text-ink-2" />
          <span data-say-lead="" className="sr-only">
            {lead ? `${lead} ${key.how.toLowerCase()}` : key.how}
          </span>
          {key.caps.map((cap) => (
            <Keycap key={cap}>{cap}</Keycap>
          ))}
          <span data-say-and="" className="sr-only">
            and say
          </span>
        </>
      ) : (
        lead && <span data-say-lead="">{lead}</span>
      )}
      {say.map((s, i) => (
        <Fragment key={s.words}>
          {i > 0 && i === say.length - 1 && <span aria-hidden="true">or</span>}
          <span className="whitespace-nowrap">
            {s.run ? (
              <button
                data-raw="word"
                type="button"
                onClick={s.run}
                className="rounded-[6px] px-0.5 font-medium whitespace-nowrap text-ink transition-colors hover:bg-paper"
              >
                “{s.words}”
              </button>
            ) : (
              <span className="font-medium whitespace-nowrap text-ink">“{s.words}”</span>
            )}
            {i < say.length - 2 && (
              <span aria-hidden="true" className="text-ink-3">
                ,
              </span>
            )}
          </span>
        </Fragment>
      ))}
      {tail}
    </p>
  );
}
