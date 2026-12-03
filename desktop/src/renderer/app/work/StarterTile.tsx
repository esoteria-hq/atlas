// A start key in `Start something` (DESIGN-ROUND-START-TILES 2.1, 7.1, 7.2; FIX-SPEC-AREAS 4.3,
// A-R10, A-R11; RULINGS-AREAS S-6): a door, not a thing, so a chalk key, 144 px tall, with no shadow
// at rest. Its 24 px top row: its glyph at 22 px in ink, then its true subject (24 px faces, or the
// next meeting's time) or its app's 24 px seat; at the right, small, the pin mark or `New`. At its
// foot, its title and its line: its subject named in words when it has one (ESO-168), else the
// start's words (start-line.ts) or, once it has made something, when it last did; one that can't run
// says what it needs there instead. It draws no peek of what it made: that thing is already a card
// on the board above (C4). Hover and focus raise it and show
// the pin key; held, it keeps its hairline and loses its lift. One that needs an app opens that app's connect steps. Return starts it; `P` pins or
// unpins it. It shows what the user gets and the words that start it, never a skill's name,
// description or id.
import { type KeyboardEvent, type RefObject, useRef } from "react";
import type { Connector } from "../../api/connectors";
import { Icon, type IconName } from "../../components/icon";
import { listKey } from "../../components/long-list";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { weekdayDateOf } from "../../lib/time";
import { useFirstFitting } from "../../lib/use-first-fitting";
import { useTileLit } from "../../lib/keyboard-focus";
import { cn } from "../../lib/utils";
import { initials } from "../rolodex";
import type { ListedStarter, Starter } from "./areas";
import { AppMark } from "./board";
import { KindMark } from "./KindMark";
import { quoted } from "./next-moves";
import { isShortened, lineCandidates, lineText, type StartLine, startLine } from "./start-line";
import type { LastMade } from "./starter-order";
import { type Subject, subjectLines } from "./starter-subject";
import { NewMark } from "./StarterSearch";
import { lastMade as lastMadeWords, needsApp, PIN, PINNED, UNPIN } from "./work-words";

/** A key's shape, shared by the connect key (2.1): 144 px fixed, words at the foot; its fill and
 * shadow change over a tap's time, never under reduced motion; under Increase Contrast it takes the
 * 1 px ink-3 edge the raise and the card take (paper.css), the focus outline kept. */
export const KEY = cn(
  "flex h-36 w-full flex-col rounded-[10px] p-4 text-left outline-offset-2",
  "transition-[background-color,box-shadow] duration-(--dur-tap) ease-(--ease-paper) motion-reduce:transition-none",
  "contrast-more:not-focus-visible:outline contrast-more:not-focus-visible:outline-1",
  "contrast-more:not-focus-visible:outline-offset-0 contrast-more:not-focus-visible:outline-ink-3",
);

/** At rest chalk with nothing around it; raised, the app's raise; held, the raise without its lift:
 * white with its hairline (7.2). The chip under the box is the same material at a line's size: the
 * Button's `start` variant (`.btn-start`, paper.css). */
export const keyLook = (raised: boolean) =>
  raised ? "raise active:shadow-(--shadow-edge)" : "bg-paper";

/** A seat for an app's mark on a key: 24 px, radius 6, white with the face's hair-2 ring so it
 * shows on chalk, its logo as before (2.1; 8.3 H1). */
export const APP_SEAT =
  "flex [&>span]:size-6 [&>span]:rounded-[6px] [&>span]:bg-paper-2 [&>span]:text-label [&>span]:shadow-[inset_0_0_0_1px_var(--color-hair-2)] [&>span>svg]:size-3.5";

/** A start's line is at most two lines. */
const LINES = 2;

/** The line `starter` shows, fitted to its two lines before the key paints, and again whenever the
 * key changes size or the window's fonts arrive (`useFirstFitting`). With no layout to ask, the
 * longest shows. */
export function useFittedLine(
  starter: Pick<Starter, "say" | "whole" | "ends">,
  key: RefObject<HTMLElement | null>,
  line: RefObject<HTMLElement | null>,
  quotes = true,
): StartLine {
  const candidates = lineCandidates(starter);
  const texts = candidates.map((one) => (quotes ? lineText(one) : plainText(one)));
  const at = useFirstFitting(texts, key, line, LINES);
  return startLine(
    starter,
    (one) => one.form === candidates[at]?.form && one.words === candidates[at]?.words,
  );
}

/** A line with no quotes (a connector's own words): a shortened one ends in a no-break space and
 * one ellipsis. */
export const plainText = (line: StartLine) =>
  isShortened(line) ? `${line.words}\u00a0…` : line.words;

export function StarterTile({
  starter,
  mark,
  pinned,
  isNew,
  app,
  made,
  subject = null,
  waits,
  onStart,
  onConnect,
  onPin,
}: {
  starter: ListedStarter;
  /** Its glyph from the app's own icon set. */
  mark: IconName;
  pinned: boolean;
  isNew: boolean;
  /** The one app it works through, or waits on when it cannot run and one is offered. */
  app: Pick<Connector, "id" | "connector" | "monogram" | "name"> | null;
  /** What it last made here: the line then says when (V-R5; C4). */
  made: LastMade | null;
  /** Its true subject today, from the subject table (starter-subject.ts), drawn beside its glyph. */
  subject?: Subject | null;
  /** Atlas can't be reached, or its model is off: a press does nothing. */
  waits: boolean;
  onStart: () => void;
  onConnect: () => void;
  onPin: () => void;
}) {
  // One tile lit in the window (8.3 H14): keyboard-led, the one holding focus; else the one under
  // the pointer. The flag is followed live, so Home or an arrow that moves no focus still lights the
  // key with its ring (A-KEYS-7 3a).
  const { lit: raised, on } = useTileLit();
  const needs = !starter.canRun;
  const key = useRef<HTMLButtonElement>(null);
  const lineRef = useRef<HTMLSpanElement>(null);
  const fitted = useFittedLine(starter, key, lineRef);
  const subjectTexts = subject ? subjectLines(subject) : [];
  const subjectLine = subjectTexts[useFirstFitting(subjectTexts, key, lineRef, LINES)] ?? null;
  const words = quoted(starter);
  const madeLine = made ? lastMadeWords(weekdayDateOf(made.at)).replace(/^ · /, "") : null;
  const needsLine = needs ? needsApp(starter.needsName ?? "") : null;
  const description = [words, subjectTexts[0], madeLine, needsLine].filter(Boolean).join(", ");
  const press = () => {
    if (needs) return onConnect();
    if (waits) return;
    onStart();
  };
  const keys = (event: KeyboardEvent<HTMLButtonElement>) => {
    const pin = event.key === "p" || event.key === "P";
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    // A start that is not lit does nothing from a key: focus put here by code or the pointer, the
    // window not keyboard-led, no pointer over it (STOP-LINE; A-KEYS-8 ruling 2).
    if (!raised && (pin || event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      return;
    }
    if (!pin) return;
    event.preventDefault();
    onPin();
  };
  return (
    <li
      // Keyed, so keep-place notes the start that was left and gives it focus back on coming back
      // to the page (Rule C.6), as main's starts are keyed; by its title, since a skill's id never
      // reaches the DOM (A-R10).
      {...listKey(`starter:${starter.title}`)}
      className="relative flex min-w-0 flex-col gap-1"
      onPointerEnter={on.onPointerEnter}
      onPointerLeave={on.onPointerLeave}
    >
      <button
        ref={key}
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        // Named by its title alone: a skill's id never reaches the DOM (A-R10).
        data-starter-tile={starter.title}
        data-tile-cell=""
        aria-label={starter.title}
        aria-description={description}
        aria-disabled={needs || waits || undefined}
        onClick={press}
        onKeyDown={keys}
        onFocus={on.onFocus}
        onBlur={on.onBlur}
        className={cn(KEY, keyLook(raised))}
      >
        <span data-key-top="" className="flex h-6 items-center justify-between gap-2">
          <Leading subject={subject} app={app} mark={mark} />
          {/* The pin key sits here on the raised key, so the small mark steps aside for it. */}
          <span className={cn("flex items-center", raised && "invisible")}>
            {pinned ? (
              <span role="img" aria-label={PINNED} title={PINNED} className="flex">
                <Icon name="pin" size="xs" className="size-3.5 flex-none text-ink-3" />
              </span>
            ) : isNew ? (
              <NewMark />
            ) : null}
          </span>
        </span>
        <span data-key-words="" className="relative mt-auto flex min-w-0 flex-col">
          <span
            data-key-title=""
            className="text-title font-medium text-ink [overflow-wrap:anywhere] [text-wrap:balance]"
          >
            {starter.title}
          </span>
          {/* At rest, never only raised (V-R3): what it needs when it can't run, else its subject
              in words, else when it last made something, else what the start says. Only characters
              end it: no clamp (7.1); a subject that fits in no two lines leaves the line below it. */}
          <span
            ref={lineRef}
            data-start-line=""
            data-line-form={
              needsLine ? "needs" : subjectLine ? "subject" : madeLine ? "made" : fitted.form
            }
            className="mt-0.5 text-faint text-pretty text-ink-3"
          >
            {needsLine ?? subjectLine ?? madeLine ?? <LineWords line={fitted} />}
          </span>
        </span>
      </button>
      {raised && (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          tabIndex={-1}
          aria-label={pinned ? UNPIN : PIN}
          title={pinned ? UNPIN : PIN}
          data-pin-key=""
          onClick={onPin}
          // Above the raised key, whose `.raise` stands at z-index 1 (8.3 H2).
          className="absolute top-2 right-2 z-[2]"
        >
          <Icon name="pin" size="s" />
        </Button>
      )}
    </li>
  );
}

/** A line's words. A start the user finishes ends in a drawn blank, 24 px on the baseline, 3 px
 * after its last word; the last word, the blank and the closing quote never part (7.1, ruling 2). */
function LineWords({ line }: { line: StartLine }) {
  if (line.form !== "blank") return lineText(line);
  const cut = line.words.lastIndexOf(" ");
  const lead = cut < 0 ? "" : line.words.slice(0, cut + 1);
  const last = cut < 0 ? line.words : line.words.slice(cut + 1);
  return (
    <>
      {`“${lead}`}
      <span className="whitespace-nowrap">
        {last}
        <span
          aria-hidden="true"
          data-start-blank=""
          className="ml-[3px] inline-block h-0 w-6 border-b border-ink-3"
        />
        ”
      </span>
    </>
  );
}

/** The key's top row (2.1): its glyph at 22 px, then, 6 px on, its true subject (faces in 24 px
 * white seats, or the next meeting's time) or its app's 24 px seat. */
function Leading({
  subject,
  app,
  mark,
}: {
  subject: Subject | null;
  app: Pick<Connector, "id" | "connector" | "monogram" | "name"> | null;
  mark: IconName;
}) {
  return (
    <span className="flex items-center gap-1.5">
      <KindMark mark={mark} />
      {subject?.kind === "faces" && (
        // Side by side with a small gap, never overlapped (W-2).
        <span data-subject-faces="" className="flex flex-none gap-1">
          {subject.names.map((name) => (
            <span
              key={name}
              aria-hidden="true"
              data-tile-visual=""
              data-face=""
              className="grid size-6 flex-none place-items-center rounded-full bg-paper-2 text-label font-medium text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
            >
              {initials(name)}
            </span>
          ))}
        </span>
      )}
      {subject?.kind === "time" && (
        // The next outside meeting's time, in the meta size and the second ink.
        <span
          data-tile-visual=""
          data-subject-time=""
          className="flex-none text-meta text-ink-2 tabular-nums"
        >
          {subject.time}
        </span>
      )}
      {app && (
        <span data-start-app="" className={APP_SEAT}>
          <AppMark c={app} />
        </span>
      )}
    </span>
  );
}
