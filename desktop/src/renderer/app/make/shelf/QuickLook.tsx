// A quick look: the piece lifted off the shelf, large, its leaves side by side. The arrows, two
// fingers, a drag, the marks and a press on the next leaf all turn it, and past its last leaf comes
// the next piece. Space, Escape or a press beside it sets it back where it stood.
import {
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  useRef,
  useState,
} from "react";
import { Icon, type IconName } from "../../../components/icon";
import { openFile } from "../../../api/published-files";
import { Plate } from "../../../components/plate";
import { Button } from "../../../components/ui/button";
import { MediaPreview } from "../../files/MediaPreview";
import { Dialog, DialogContent, DialogTitle } from "../../../components/ui/dialog";
import { lift } from "../../../lib/use-glide";
import { cn } from "../../../lib/utils";
import { LeafArt } from "./LeafArt";
import { leafAt, ROWS } from "./leaves";
import "./look.css";
import { useRatio } from "./ShelfPiece";
import { type DrawnLeaf, lightOf, RATIOS, shapeOf, type Source, useLeaves } from "./use-leaves";
import type { useLook, Way } from "./use-look";

export interface Lookable {
  readonly id: string;
  readonly title: string;
  readonly icon: IconName;
  /** Its kind in a word. */
  readonly word: string;
  readonly source: Source;
  /** What is known of it, for one with nothing of itself to show: when it was made, how it
   * stands. */
  readonly facts: readonly string[];
}

/** Held this long, Space is a look for as long as it is held. */
const HOLD_MS = 350;
/** A wheel this far turns one leaf, and rests before the next. */
const WHEEL_PX = 50;
const WHEEL_REST_MS = 260;
/** A drag this far, or a flick this fast, turns the leaf. */
const DRAG_PART = 0.18;
const FLICK_PX_MS = 0.45;

export function QuickLook({
  items,
  look,
  onOpen,
  keysOf,
}: {
  /** What stands on the shelf, in order. */
  items: readonly Lookable[];
  /** Which of them is up, and the way on from it. */
  look: ReturnType<typeof useLook>;
  onOpen: (id: string) => void;
  /** The shelf's own keys for a piece: pin it, download it. */
  keysOf?: ((id: string) => ReactNode) | undefined;
}) {
  const item = items.find((one) => one.id === look.at);
  // Which leaf a piece opens at, coming to it from after it: its last.
  const [from, setFrom] = useState<"start" | "end">("start");
  if (!item) return null;
  return (
    <Dialog open onOpenChange={(open) => !open && look.close()}>
      <Looked
        item={item}
        from={from}
        pressed={look.pressed}
        ends={look.ends}
        onGo={(way, back) => {
          if (look.go(way)) setFrom(back ? "end" : "start");
        }}
        onClose={look.close}
        onOpen={() => onOpen(item.id)}
        keys={keysOf?.(item.id)}
      />
    </Dialog>
  );
}

/** A sheet with few rows is as tall as its rows, not as tall as a page. */
function rowsRatio(leaves: readonly DrawnLeaf[]): number | null {
  const [leaf] = leaves;
  if (leaves.length !== 1 || leaf?.as !== "cells" || leaf.rows.length >= ROWS) return null;
  return Math.min(3.4, (RATIOS.sheet * (ROWS + 1)) / (leaf.rows.length + 1));
}

const placeOf = (i: number): CSSProperties & Record<`--${string}`, number> => ({ "--i": i });

const artOf = (id: string) =>
  document.querySelector<HTMLElement>(`[data-look="${CSS.escape(id)}"] .leaf-art`);

function Looked({
  item,
  from,
  pressed,
  ends,
  onGo,
  onClose,
  onOpen,
  keys,
}: {
  item: Lookable;
  from: "start" | "end";
  /** When Space was pressed to open it, if it was; let go late, the look goes with it. */
  pressed: number | null;
  /** Nothing stands on that side of it. */
  ends: { readonly left: boolean; readonly right: boolean };
  /** `back`: come to from after it, so at its last leaf. */
  onGo: (way: Way, back: boolean) => void;
  onClose: () => void;
  onOpen: () => void;
  keys: ReactNode;
}) {
  const leaves = useLeaves(item.source, { near: true, held: true, large: true });
  const [ratio, settle] = useRatio(item.source);
  // Where the user turned to, in the piece they turned it in.
  const [turnedTo, setTurnedTo] = useState<{ of: string; leaf: number } | null>(null);
  const turned = turnedTo?.of === item.id ? turnedTo.leaf : null;
  const setTurned = (leaf: number) => setTurnedTo({ of: item.id, leaf });
  const count = leaves.length;
  const up = Math.max(0, Math.min(count - 1, turned ?? (from === "end" ? count - 1 : 0)));
  const track = useRef<HTMLDivElement>(null);
  const wheel = useRef({ far: 0, rest: 0 });
  const drag = useRef<{ x: number; at: number; moved: boolean } | null>(null);
  const closing = useRef(false);

  const leafUp = () =>
    track.current?.querySelector<HTMLElement>("[data-leaf-up] .leaf-art") ?? null;

  // It rises from its own place on the shelf; one come to from another is already up.
  const risen = useRef(false);
  const rise = (node: HTMLDivElement | null) => {
    track.current = node;
    if (!node || risen.current) return;
    risen.current = true;
    const art = node.querySelector<HTMLElement>("[data-leaf-up] .leaf-art");
    const stood = artOf(item.id);
    if (art && stood) void lift(art, stood.getBoundingClientRect(), "up");
  };

  const close = async () => {
    if (closing.current) return;
    closing.current = true;
    const art = leafUp();
    const stood = artOf(item.id);
    if (art && stood) await lift(art, stood.getBoundingClientRect(), "down");
    onClose();
  };

  const turn = (by: 1 | -1) => {
    const next = up + by;
    if (next >= 0 && next < count) setTurned(next);
    else onGo(by > 0 ? "right" : "left", by < 0);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    const onKey = event.target instanceof Element && event.target.closest("button") !== null;
    const act = {
      ArrowRight: () => turn(1),
      ArrowLeft: () => turn(-1),
      ArrowDown: () => onGo("down", false),
      ArrowUp: () => onGo("up", false),
      Home: () => setTurned(0),
      End: () => setTurned(count - 1),
      ...(onKey ? {} : { Enter: onOpen, " ": () => !event.repeat && void close() }),
    }[event.key];
    if (!act) return;
    event.preventDefault();
    act();
  };

  const go = (px: number) => track.current?.style.setProperty("--drag", `${px}px`);
  const grab = (event: ReactPointerEvent) => {
    if (event.button !== 0) return;
    drag.current = { x: event.clientX, at: event.timeStamp, moved: false };
  };
  const pull = (event: ReactPointerEvent<HTMLDivElement>) => {
    const held = drag.current;
    if (!held) return;
    const by = event.clientX - held.x;
    if (!held.moved && Math.abs(by) < 4) return;
    if (!held.moved) event.currentTarget.setPointerCapture?.(event.pointerId);
    held.moved = true;
    // Past either end it gives a little and no more.
    const against = (by > 0 && up === 0 && ends.left) || (by < 0 && up === count - 1 && ends.right);
    event.currentTarget.dataset.dragging = "";
    go(against ? by * 0.25 : by);
  };
  const letGo = (event: ReactPointerEvent<HTMLDivElement>) => {
    const held = drag.current;
    drag.current = null;
    delete event.currentTarget.dataset.dragging;
    go(0);
    if (!held?.moved) return;
    const by = event.clientX - held.x;
    const speed = Math.abs(by) / Math.max(1, event.timeStamp - held.at);
    const wide = leafUp()?.clientWidth ?? 600;
    if (Math.abs(by) > wide * DRAG_PART || speed > FLICK_PX_MS) turn(by < 0 ? 1 : -1);
  };

  // A piece with nothing of itself to show says what is known of it, on a card its own size.
  const bare = leaves[0]?.as === "bare";
  const style: CSSProperties & Record<`--${string}`, number> = {
    "--ratio": bare ? 1.5 : (rowsRatio(leaves) ?? ratio),
    "--up": up,
  };
  return (
    <DialogContent
      scrim="blur"
      data-quick-look={item.id}
      tabIndex={-1}
      className="inset-0 flex flex-col overflow-hidden"
      style={style}
      onOpenAutoFocus={(event) => {
        event.preventDefault();
        if (event.currentTarget instanceof HTMLElement) event.currentTarget.focus();
      }}
      onCloseAutoFocus={(event) => event.preventDefault()}
      onEscapeKeyDown={(event) => {
        event.preventDefault();
        void close();
      }}
      onKeyDown={onKeyDown}
      onKeyUp={(event) => {
        if (event.key !== " " || event.target !== event.currentTarget) return;
        event.preventDefault();
        // The key that opened it, held all this while: a look for as long as it was held. By when
        // it was let go, not when that was heard, so a busy machine never takes a tap for a hold.
        if (turned === null && pressed !== null && event.timeStamp - pressed > HOLD_MS)
          void close();
      }}
      onWheel={(event) => {
        const by = Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY;
        const now = event.timeStamp;
        const held = wheel.current;
        if (now < held.rest) return;
        held.far = Math.sign(by) === Math.sign(held.far) ? held.far + by : by;
        if (Math.abs(held.far) < WHEEL_PX) return;
        wheel.current = { far: 0, rest: now + WHEEL_REST_MS };
        turn(by > 0 ? 1 : -1);
      }}
    >
      <div
        className="look-stage"
        data-bare={bare || undefined}
        onClick={(event) => {
          if (event.target === event.currentTarget || event.target === track.current) void close();
        }}
        onPointerDown={grab}
        onPointerMove={pull}
        onPointerUp={letGo}
        onPointerCancel={letGo}
      >
        <div key={item.id} ref={rise} className="look-track">
          {leaves.map((leaf, i) =>
            // Only what can be seen is drawn: the leaf that is up and those beside it.
            Math.abs(i - up) > 2 ? null : (
              <div
                key={`${item.id}:${i}`}
                data-leaf-up={i === up || undefined}
                className="look-leaf"
                style={placeOf(i)}
                onClick={() => {
                  if (i !== up) setTurned(i);
                }}
              >
                {leaf.as === "bare" ? (
                  <Known item={item} />
                ) : (
                  <LeafArt
                    shape={shapeOf(item.source)}
                    light={lightOf(item.source, item.icon)}
                    leaf={leaf}
                    first={i === 0}
                    icon={item.icon}
                    word={item.word}
                    large
                    onRatio={i === 0 ? settle : undefined}
                  />
                )}
              </div>
            ),
          )}
        </div>
        {!(ends.left && up === 0) && <Side to={-1} onTurn={turn} />}
        {!(ends.right && up === count - 1) && <Side to={1} onTurn={turn} />}
      </div>
      <footer className="look-foot">
        {count > 1 && <Scrub count={count} up={up} onUp={setTurned} />}
        <div className="flex max-w-full items-center gap-2 rounded-[14px] bg-paper-2 py-2 pr-2 pl-4 shadow-(--shadow-raise)">
          <span
            data-light={lightOf(item.source, item.icon)}
            className="kind-ink flex flex-none text-ink-3"
          >
            <Icon name={item.icon} size="s" />
          </span>
          <DialogTitle className="m-0 max-w-[420px] min-w-0 truncate text-body font-medium text-ink">
            {item.title}
          </DialogTitle>
          <output className="mr-4 flex-none text-meta whitespace-nowrap text-ink-3">
            {count > 1 && `${up + 1} of ${count}`}
          </output>
          {keys}
          <Button type="button" variant="primary" size="sm" onClick={onOpen}>
            Open
          </Button>
        </div>
      </footer>
    </DialogContent>
  );
}

function Known({ item }: { item: Lookable }) {
  const file = item.source.as === "file" ? item.source.versions[0] : undefined;
  const plays = item.source.as === "file" && ["audio", "video"].includes(item.source.kind);
  return (
    <div className="leaf-art look-known">
      {file && plays ? (
        <MediaPreview
          file={{
            ...openFile(file),
            kind: item.source.as === "file" && item.source.kind === "audio" ? "audio" : "video",
          }}
        />
      ) : (
        <Plate icon={item.icon} light={lightOf(item.source, item.icon)} size="l" />
      )}
      <span className="flex min-w-0 flex-col gap-1">
        <b className="line-clamp-2 text-title font-medium [overflow-wrap:anywhere] text-ink">
          {item.title}
        </b>
        {item.facts.map((fact) => (
          <span key={fact} className="block truncate text-meta text-ink-3 first-letter:uppercase">
            {fact}
          </span>
        ))}
      </span>
    </div>
  );
}

function Side({ to, onTurn }: { to: 1 | -1; onTurn: (by: 1 | -1) => void }) {
  return (
    <Button
      type="button"
      variant="quiet"
      size="icon"
      aria-label={to > 0 ? "Next" : "Previous"}
      onClick={() => onTurn(to)}
      className={cn("absolute top-1/2 -translate-y-1/2", to > 0 ? "right-6" : "left-6")}
    >
      <Icon name={to > 0 ? "right" : "left"} size="s" />
    </Button>
  );
}

/** A mark for each leaf: pressed or pulled along, the leaf under the hand comes up. */
function Scrub({ count, up, onUp }: { count: number; up: number; onUp: (leaf: number) => void }) {
  const to = (event: ReactPointerEvent<HTMLElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    onUp(leafAt((event.clientX - box.left) / box.width, count));
  };
  return (
    <span
      aria-hidden="true"
      data-look-scrub=""
      className="look-scrub"
      style={{ width: `min(420px, ${count * 36}px)` }}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture?.(event.pointerId);
        to(event);
      }}
      onPointerMove={(event) => {
        if (event.buttons & 1) to(event);
      }}
    >
      {Array.from({ length: count }, (_, i) => (
        <i key={i} data-up={i === up || undefined} />
      ))}
    </span>
  );
}
