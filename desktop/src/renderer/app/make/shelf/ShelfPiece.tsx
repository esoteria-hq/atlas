// A piece standing on the shelf as what it is, in its own proportions, its name under it. The hand
// moving across it leafs through it: its pages, slides, rows or versions, one mark each, and it
// goes back to its first as the hand leaves.
import {
  type CSSProperties,
  type FocusEvent,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  useRef,
  useState,
} from "react";
import { Icon, type IconName } from "../../../components/icon";
import { ROVING_ROW } from "../../../components/use-roving-list";
import type { Light } from "../../../lib/lights";
import { useLaneHeight } from "../../../lib/use-lane-height";
import { useNearLane } from "../../../lib/use-near-lane";
import { cn } from "../../../lib/utils";
import { LeafArt } from "./LeafArt";
import { inRows, leafAt } from "./leaves";
import { lightOf, RATIOS, shapeOf, type Source, useLeaves } from "./use-leaves";

const isStill = ({ movementX, movementY }: { movementX: number; movementY: number }) =>
  movementX === 0 && movementY === 0;

/** What each letter does on a piece or a row the keyboard is on. */
export type Letters = Readonly<Record<string, () => void>>;

/** `letters` on a key: pressed alone they act, and a screen reader says them. */
export function lettered(letters: Letters | undefined) {
  if (!letters) return {};
  return {
    "aria-keyshortcuts": ["Space", ...Object.keys(letters).map((one) => one.toUpperCase())].join(
      " ",
    ),
    onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
      if (event.metaKey || event.ctrlKey || event.altKey || event.repeat) return;
      const act = letters[event.key.toLowerCase()];
      if (!act) return;
      event.preventDefault();
      act();
    },
  };
}

/** Pictures' own proportions, kept so one seen before stands at its width at once. */
const ratios = new Map<string, number>();
const NARROWEST = 0.6;
const WIDEST = 2;

const keyOf = (source: Source): string =>
  source.as === "file" ? (source.versions[0]?.id ?? "") : "";

/** How wide it stands for its height, and what tells it its own proportions once they are read. */
export function useRatio(source: Source): [number, (ratio: number) => void] {
  const of = keyOf(source);
  const [read, setRead] = useState<{ of: string; ratio: number } | null>(null);
  const settle = (ratio: number) => {
    const fits = Math.min(WIDEST, Math.max(NARROWEST, ratio));
    // Said again as it is drawn again, it changes nothing, or drawing would go round for ever.
    if (Math.abs((ratios.get(of) ?? 0) - fits) < 0.002) return;
    ratios.set(of, fits);
    setRead({ of, ratio: fits });
  };
  const own = read?.of === of ? read.ratio : ratios.get(of);
  return [own ?? RATIOS[shapeOf(source)], settle];
}

function Name({
  light,
  icon,
  title,
  unread = false,
  note,
}: {
  light: Light;
  icon: IconName;
  title: string;
  unread?: boolean;
  /** Under it, on a line of its own: how the work on it stands. */
  note?: ReactNode;
}) {
  return (
    <span
      data-tile-caption=""
      className="mt-3 flex h-8 items-start gap-1.5 text-meta leading-4 text-ink"
    >
      <span data-light={light} className="kind-ink flex flex-none text-ink-3">
        <Icon name={icon} size="s" solid={unread} />
      </span>
      <span className="flex min-w-0 flex-col">
        <span
          data-piece-name=""
          className={cn(
            "[overflow-wrap:anywhere] font-medium",
            note ? "line-clamp-1" : "line-clamp-2",
          )}
        >
          {title}
        </span>
        {note}
      </span>
      {unread && (
        <span data-unread="" className="mt-[5px] size-1.5 flex-none rounded-full bg-ink" />
      )}
    </span>
  );
}

export function ShelfPiece({
  source,
  icon,
  title,
  word,
  label,
  description,
  unread = false,
  selected = false,
  lifted = false,
  waits = false,
  mark,
  note,
  keys,
  className,
  button,
  data,
  letters,
  onOpen,
  onHeld,
}: {
  source: Source;
  icon: IconName;
  title: string;
  /** Its kind, said on it where there is nothing of it to show. */
  word: string;
  label: string;
  description?: string | undefined;
  unread?: boolean;
  selected?: boolean;
  /** It is up in the quick look, so its place stands empty. */
  lifted?: boolean;
  /** It can't be pressed yet, and says so. */
  waits?: boolean;
  /** On its corner: how many versions it has. */
  mark?: ReactNode;
  note?: ReactNode;
  /** Its own keys, over it while the hand or focus is on it. */
  keys?: ReactNode;
  className?: string | undefined;
  /** What its key also carries. */
  button?: Readonly<Record<`data-${string}`, string>> | undefined;
  data?: Readonly<Record<`data-${string}`, string>> | undefined;
  /** What a letter does while the keyboard is on it: its keys are the hand's. */
  letters?: Letters | undefined;
  onOpen: () => void;
  /** The hand or the focus came to it, or left it. */
  onHeld?: ((held: boolean) => void) | undefined;
}) {
  const art = useRef<HTMLSpanElement>(null);
  const near = useNearLane(art);
  const [held, setHeld] = useState(false);
  const [up, setUp] = useState(0);
  const leaves = useLeaves(source, { near, held });
  const [ratio, settle] = useRatio(source);
  const light = lightOf(source, icon);
  const at = Math.min(up, leaves.length - 1);
  const leaf = leaves[at] ?? { as: "waiting" as const };
  const leafing = (event: ReactPointerEvent<HTMLElement>) => {
    // The shelf going by under a still pointer is not the hand on a piece.
    if (event.pointerType === "touch" || isStill(event)) return;
    if (!held) setHeld(true);
    const box = art.current?.getBoundingClientRect();
    if (box?.width) setUp(leafAt((event.clientX - box.left) / box.width, leaves.length));
  };
  const style: CSSProperties & Record<`--${string}`, number> = { "--ratio": ratio };
  return (
    <li
      {...data}
      data-shelf-piece=""
      data-walk-item={light}
      data-lifted={lifted || undefined}
      data-held={held || undefined}
      style={style}
      className={cn("shelf-piece group/item", className)}
      onPointerEnter={() => onHeld?.(true)}
      onFocus={() => onHeld?.(true)}
      onBlur={() => onHeld?.(false)}
      onPointerMove={leafing}
      onPointerLeave={() => {
        onHeld?.(false);
        setHeld(false);
        setUp(0);
      }}
    >
      <button
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        {...button}
        aria-label={label}
        aria-description={description}
        aria-disabled={waits || undefined}
        title={title}
        {...lettered(letters)}
        onClick={onOpen}
        className="block w-full rounded-[6px] text-left outline-offset-4"
      >
        <span
          ref={art}
          data-tile-cell=""
          data-light={light}
          data-more={leaves.length > 1 || undefined}
          className="shelf-art"
        >
          <span
            className={cn(
              "block size-full rounded-[6px]",
              selected && "ring-2 ring-ink ring-offset-2",
            )}
          >
            <LeafArt
              shape={shapeOf(source)}
              light={light}
              leaf={leaf}
              first={at === 0}
              blank={source.as === "blank"}
              icon={icon}
              word={word}
              onRatio={at === 0 ? settle : undefined}
            />
          </span>
          {mark}
          <Marks count={leaves.length} up={at} />
        </span>
        <Name light={light} icon={icon} title={title} unread={unread} note={note} />
      </button>
      {keys}
    </li>
  );
}

/** A piece alone, out of the shelf and as tall as it is asked to be (a file in a chat): the hand
 * leafs through it the same way. */
export function PieceArt({
  source,
  icon,
  word,
  height,
}: {
  source: Source;
  icon: IconName;
  word: string;
  height: number;
}) {
  const [held, setHeld] = useState(false);
  const [up, setUp] = useState(0);
  const leaves = useLeaves(source, { near: true, held });
  const [ratio, settle] = useRatio(source);
  const at = Math.min(up, leaves.length - 1);
  return (
    <span
      data-light={lightOf(source, icon)}
      data-more={leaves.length > 1 || undefined}
      style={{ height, width: Math.round(height * ratio) }}
      className="shelf-art piece-art"
      onPointerMove={(event) => {
        if (event.pointerType === "touch") return;
        setHeld(true);
        const box = event.currentTarget.getBoundingClientRect();
        if (box.width) setUp(leafAt((event.clientX - box.left) / box.width, leaves.length));
      }}
      onPointerLeave={() => {
        setHeld(false);
        setUp(0);
      }}
    >
      <LeafArt
        shape={shapeOf(source)}
        light={lightOf(source, icon)}
        leaf={leaves[at] ?? { as: "waiting" }}
        first={at === 0}
        blank={source.as === "blank"}
        icon={icon}
        word={word}
        onRatio={at === 0 ? settle : undefined}
      />
      <Marks count={leaves.length} up={at} />
    </span>
  );
}

/** A place on the shelf for what isn't a piece yet. */
export function ShelfSpot({
  ratio,
  data,
  children,
}: {
  ratio: number;
  data?: Readonly<Record<`data-${string}`, string>> | undefined;
  children: ReactNode;
}) {
  const style: CSSProperties & Record<`--${string}`, number> = { "--ratio": ratio };
  return (
    <li {...data} data-walk-item="" style={style} className="shelf-piece">
      {children}
    </li>
  );
}

function Marks({ count, up }: { count: number; up: number }) {
  if (count < 2) return null;
  return (
    <span aria-hidden="true" data-leaf-marks={count} className="leaf-marks">
      {Array.from({ length: count }, (_, i) => (
        <i key={i} data-up={i === up || undefined} />
      ))}
    </span>
  );
}

/** The pieces of one stretch of the lane, in as many rows as there is room for. */
export function ShelfRows<T>({
  items,
  rows,
  ratioOf,
  label,
  children,
}: {
  items: readonly T[];
  rows: number;
  ratioOf: (item: T) => number;
  label?: string | undefined;
  children: (item: T) => ReactNode;
}) {
  return inRows(items, rows, ratioOf).map((row, i) => (
    <ul key={i} aria-label={label} className="shelf-row">
      {row.map(children)}
    </ul>
  ));
}

/** What stands on a lane: its rows by the room there is, and the lane going along with the
 * keyboard. */
export function Shelf({ children }: { children: (rows: number) => ReactNode }) {
  const [ref, high] = useLaneHeight();
  const rows = high === null ? 2 : high < 430 ? 1 : high < 820 ? 2 : 3;
  const style: CSSProperties & Record<`--${string}`, number> = { "--rows": rows };
  return (
    <div ref={ref} onFocus={bringAlong} className="shelf" style={style}>
      {children(rows)}
    </div>
  );
}

/** The lane goes along with the keyboard: what takes focus comes whole into view. */
function bringAlong(event: FocusEvent<HTMLElement>): void {
  const piece = event.target.closest("[data-walk-item]");
  if (piece) showOnLane(piece);
}

export function showOnLane(piece: Element): void {
  const lane = piece.closest<HTMLElement>("[data-walk-lane]");
  if (!lane) return;
  const edge = Number.parseFloat(getComputedStyle(lane).scrollPaddingLeft) || 0;
  const box = piece.getBoundingClientRect();
  const room = lane.getBoundingClientRect();
  const by =
    box.left < room.left + edge
      ? box.left - room.left - edge
      : box.right > room.right - edge
        ? box.right - room.right + edge
        : 0;
  if (by) lane.scrollLeft += by;
}
