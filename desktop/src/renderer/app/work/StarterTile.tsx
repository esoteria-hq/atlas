// A start in `Start something`: its glyph engraved on a tile and its title beside it, seen before
// it is read. The plate's corner wears the mark of the app it uses. A line comes under the title
// only when there is something of the user's own to say: who or when it is about, by their faces
// or its time, what it still needs, or when it last made something. The words that start it stay in
// its description and its tooltip. Hover and focus raise it and show the pin key; held, it keeps
// its hairline and loses its lift. One that waits on an app says to connect it, and a press does.
// Return starts it; `P` pins or unpins it. It never shows a skill's name, description or id.
import { type KeyboardEvent, useRef } from "react";
import type { Connector } from "../../api/connectors";
import { Icon, type IconName } from "../../components/icon";
import { listKey } from "../../components/long-list";
import { Face } from "../../components/face";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { weekdayDateOf } from "../../lib/time";
import { useFirstFitting } from "../../lib/use-first-fitting";
import { useTileLit } from "../../lib/keyboard-focus";
import { cn } from "../../lib/utils";
import { initials } from "../rolodex";
import type { ListedStarter } from "./areas";
import { AppMark } from "./board";
import { KindMark } from "./KindMark";
import { quoted } from "./next-moves";
import type { LastMade } from "./starter-order";
import { type Subject, subjectLines } from "./starter-subject";
import { NewMark } from "./StarterSearch";
import { connectApp, lastMade as lastMadeWords, needsApp, PIN, PINNED, UNPIN } from "./work-words";

/** A mark's rim where it lies on a tile's corner. */
const ON_PAPER = "ring-2 ring-paper-2";

/** At rest flat on the page; raised, the app's raise; held, the raise without its lift. */
export const keyLook = (raised: boolean, rest = "") =>
  raised ? "raise active:shadow-(--shadow-edge)" : rest;

/** The seat an app's mark sits in, inside the corner of a start's plate: 18 px, white. */
const APP_SEAT =
  "absolute right-px bottom-px flex [&>span]:size-[18px] [&>span]:rounded-[6px] [&>span]:bg-paper-2 [&>span]:text-[11px] [&>span]:shadow-(--shadow-card) [&>span>*]:size-3";

const LINES = 1;

export function StarterTile({
  starter,
  mark,
  pinned,
  isNew,
  app,
  made,
  subject = null,
  waits,
  says = false,
  dim = false,
  onHint,
  onStart,
  onConnect,
  onPin,
}: {
  starter: ListedStarter;
  mark: IconName;
  pinned: boolean;
  isNew: boolean;
  app: Pick<Connector, "id" | "monogram" | "name" | "identity" | "copy"> | null;
  made: LastMade | null;
  subject?: Subject | null;
  waits: boolean;
  /** In a big window, what it would ask, under a name with nothing newer to say. */
  says?: boolean;
  /** The words in the box name other starts. */
  dim?: boolean;
  /** Told as the hand or focus comes on it and leaves. */
  onHint?: (on: boolean) => void;
  onStart: () => void;
  onConnect: () => void;
  onPin: () => void;
}) {
  // One tile lit in the window: keyboard-led, the one holding focus; else the one under
  // the pointer. The flag is followed live, so Home or an arrow that moves no focus still lights
  // the key with its ring.
  const { lit: raised, on } = useTileLit();
  const needs = !starter.canRun;
  const key = useRef<HTMLButtonElement>(null);
  const lineRef = useRef<HTMLSpanElement>(null);
  const subjectTexts = subject ? subjectLines(subject) : [];
  const subjectLine = subjectTexts[useFirstFitting(subjectTexts, key, lineRef, LINES)] ?? null;
  const words = quoted(starter);
  const madeLine = made ? lastMadeWords(weekdayDateOf(made.at)).replace(/^ · /, "") : null;
  const needsLine = needs ? needsApp(starter.needsName ?? "") : null;
  const description = [words, subjectTexts[0], madeLine, needsLine].filter(Boolean).join(", ");
  const line = needsLine ?? subjectLine ?? madeLine;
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
      className="relative min-w-0"
      onPointerEnter={() => {
        on.onPointerEnter();
        onHint?.(true);
      }}
      onPointerLeave={() => {
        on.onPointerLeave();
        onHint?.(false);
      }}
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
        title={words}
        onClick={press}
        onKeyDown={keys}
        onFocus={() => {
          on.onFocus();
          onHint?.(true);
        }}
        onBlur={() => {
          on.onBlur();
          onHint?.(false);
        }}
        className={cn(
          "group flex min-h-[56px] w-full min-w-0 items-center gap-3 rounded-[10px] px-2 py-1.5 text-left outline-offset-2",
          "transition-[background-color,box-shadow,opacity] duration-(--dur-tap) ease-(--ease-paper) motion-reduce:transition-none",
          keyLook(raised),
          dim && !raised && "opacity-40",
        )}
      >
        <span data-key-mark="" className="relative flex flex-none">
          <KindMark mark={mark} />
          {app && (
            <span data-key-end="" data-start-app="" className={APP_SEAT}>
              <AppMark c={app} />
            </span>
          )}
          <span className="absolute -top-1.5 -right-1.5 flex">
            {pinned ? (
              <span
                role="img"
                aria-label={PINNED}
                title={PINNED}
                className="grid size-5 place-items-center rounded-full bg-paper-2 text-ink-2 shadow-(--shadow-card)"
              >
                <Icon name="pin" size="xs" className="size-3" />
              </span>
            ) : isNew ? (
              <span className="rounded-[6px] bg-paper-2 px-1.5 shadow-(--shadow-card)">
                <NewMark />
              </span>
            ) : null}
          </span>
        </span>
        <span data-key-words="" className="flex min-w-0 flex-1 flex-col">
          <span
            data-key-title=""
            className="text-meta leading-[1.3] font-medium text-ink [overflow-wrap:anywhere] [text-wrap:balance]"
          >
            {starter.title}
          </span>
          {says && !line && (
            <span aria-hidden="true" className="mt-0.5 line-clamp-2 text-faint text-ink-3">
              {words}
            </span>
          )}
          {line && (
            <span className="mt-0.5 flex min-w-0 items-center gap-1.5">
              {!needsLine && subject && <SubjectMark subject={subject} />}
              <span
                ref={lineRef}
                data-start-line=""
                data-line-form={needsLine ? "needs" : subjectLine ? "subject" : "made"}
                className="min-w-0 text-faint text-ink-3"
              >
                {needs ? (
                  <span className="inline-flex items-center gap-1 font-medium text-ink">
                    {connectApp(starter.needsName ?? "")}
                    <Icon name="right" size="xs" />
                  </span>
                ) : (
                  line
                )}
              </span>
            </span>
          )}
        </span>
      </button>
      {raised && (
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          tabIndex={-1}
          aria-label={pinned ? UNPIN : PIN}
          title={pinned ? UNPIN : PIN}
          data-pin-key=""
          onClick={onPin}
          // Above the raised key, whose `.raise` stands at z-index 1.
          className="absolute top-1/2 right-1.5 z-[2] -translate-y-1/2"
        >
          <Icon name="pin" size="xs" />
        </Button>
      )}
    </li>
  );
}

/** Who or when a start is about, before the line that says so. */
function SubjectMark({ subject }: { subject: Subject }) {
  if (subject.kind === "time")
    return (
      <span
        data-tile-visual=""
        data-subject-time=""
        className="flex-none text-faint font-medium whitespace-nowrap text-ink"
      >
        {subject.time}
      </span>
    );
  return (
    <span data-subject-faces="" className="flex flex-none -space-x-1.5">
      {subject.names.map((name) => (
        <Face key={name} name={name} initials={initials(name)} size="s" className={ON_PAPER} />
      ))}
    </span>
  );
}
