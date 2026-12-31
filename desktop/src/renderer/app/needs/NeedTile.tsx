// One thing waiting on the tray: its plate, its title and one line, in its kind's ink. A press
// opens it where it stands; under the pointer it shows its two keys.
import { type ReactNode, useId, useRef, useState } from "react";
import { type seenOf, useCardSeen } from "../../api/card-seen";
import { Icon, type IconName } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { Plate } from "../../components/plate";
import { ROVING_ROW } from "../../components/use-roving-list";
import type { Light } from "../../lib/lights";
import { cn } from "../../lib/utils";
import { UndoBar } from "../../components/say";
import { type Heard, pressUndoMs } from "../../store/voice";
import { LiftsOff } from "./LiftsOff";
import { nearView } from "./near-view";
import "./needs-tray.css";

export const inkOf = (icon: IconName): Light => lightOfIcon(icon) ?? "lake";

export function NeedTile({
  id,
  icon,
  mark,
  title,
  line,
  keepsLine = false,
  end,
  waits = false,
  heldBy,
  label,
  description,
  seen,
  keys,
  onOpen,
}: {
  id: string;
  icon: IconName;
  /** The app's logo or the day it is about, in its icon's place. */
  mark?: ReactNode;
  title: string;
  /** One line at its foot: who, what it is about. */
  line?: string | undefined;
  /** The line tells it from another like it, so it shows even beside its money or faces. */
  keepsLine?: boolean;
  /** At the foot's end: its money, or its state. */
  end?: ReactNode;
  /** Atlas is stopped on it: its plate is the deep one. */
  waits?: boolean;
  /** The thing before it, which holds it: it can't go until that does. */
  heldBy?: string | undefined;
  label: string;
  description?: string | undefined;
  seen: ReturnType<typeof seenOf>;
  keys?: ReactNode;
  onOpen: () => void;
}) {
  const described = useId();
  const tile = useRef<HTMLButtonElement>(null);
  useCardSeen(tile, seen);
  const [near, setNear] = useState(false);
  const [watch] = useState(() => nearView(() => setNear(true)));
  return (
    <>
      <button
        ref={tile}
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        data-need-row={id}
        data-list-key={id}
        data-held-by={heldBy}
        aria-label={label}
        aria-describedby={description ? described : undefined}
        data-light={inkOf(icon)}
        onClick={onOpen}
        className="need-tile leaf group"
      >
        <span ref={watch} hidden />
        <LiftsOff need={id} />
        <span className={cn("relative flex-none self-start", heldBy && "opacity-60")}>
          {mark ?? <Plate icon={icon} size="m" tone={waits ? "ink" : "paper"} />}
        </span>
        <span className="need-title">{title}</span>
        <span className="need-line">
          {line && (
            <span data-about={keepsLine ? "kept" : ""} className="min-w-0 flex-1 truncate">
              {line}
            </span>
          )}
          {near && end}
        </span>
      </button>
      {near && keys && <span className="need-keys">{keys}</span>}
      {description && (
        <span id={described} hidden>
          {description}
        </span>
      )}
    </>
  );
}

/** A send flicked away, in the place it left: how long it can still be taken back, and the key
 * that does. */
export function WaitsTile({ heard, onUndo }: { heard: Heard | "going"; onUndo: () => void }) {
  return (
    <div className="need-waits">
      {heard === "going" ? (
        <span className="text-meta text-ink-3">Sending</span>
      ) : (
        <UndoBar said={null} doing="Sending" at={heard.at} wait={pressUndoMs()} onUndo={onUndo} />
      )}
    </div>
  );
}

/** What stands where a list was folded: the rest and the money in them, and a press to see them. */
export function MoreTile({
  words,
  money,
  onOpen,
}: {
  words: string;
  money: string | null;
  onOpen: () => void;
}) {
  return (
    <li className="need-cell" data-need-cell="more">
      <button
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        onClick={onOpen}
        className="need-tile leaf"
      >
        <span className="need-title">{words}</span>
        {money && <span className="font-medium text-ink">{money}</span>}
        <Icon name="right" size="s" className="text-ink-3" />
      </button>
    </li>
  );
}
