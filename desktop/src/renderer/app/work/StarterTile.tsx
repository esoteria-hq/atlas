// A start key in `Start something`: what the user gets and the words that start it, never a skill.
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

export const KEY = cn(
  "flex h-36 w-full flex-col rounded-[10px] p-4 text-left outline-offset-2",
  "transition-[background-color,box-shadow] duration-(--dur-tap) ease-(--ease-paper) motion-reduce:transition-none",
  "contrast-more:not-focus-visible:outline contrast-more:not-focus-visible:outline-1",
  "contrast-more:not-focus-visible:outline-offset-0 contrast-more:not-focus-visible:outline-ink-3",
);

export const keyLook = (raised: boolean) =>
  raised ? "raise active:shadow-(--shadow-edge)" : "bg-paper";

export const APP_SEAT =
  "flex [&>span]:size-6 [&>span]:rounded-[6px] [&>span]:bg-paper-2 [&>span]:text-label [&>span]:shadow-[inset_0_0_0_1px_var(--color-hair-2)] [&>span>svg]:size-3.5";

const LINES = 2;

/** Refits before paint, on resize and when fonts arrive; with no layout, the longest shows. */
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

/** A line with no quotes; a shortened one ends in a no-break space and one ellipsis. */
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
  mark: IconName;
  pinned: boolean;
  isNew: boolean;
  app: Pick<Connector, "id" | "connector" | "monogram" | "name"> | null;
  made: LastMade | null;
  subject?: Subject | null;
  waits: boolean;
  onStart: () => void;
  onConnect: () => void;
  onPin: () => void;
}) {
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
          className="absolute top-2 right-2 z-[2]"
        >
          <Icon name="pin" size="s" />
        </Button>
      )}
    </li>
  );
}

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
