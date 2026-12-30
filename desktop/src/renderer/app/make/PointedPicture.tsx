// An opened picture the user points at: what is under the pointer lights up and says its name, and
// a click there (or a right-click) pins a comment on it.
import { useQuery } from "@tanstack/react-query";
import { type MouseEvent, useRef, useState } from "react";
import type { ArtifactView, PictureParts } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { pictureDraftQuery } from "../../api/picture-drafts";
import { useFilesApi } from "../../api/published-files";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { usePicture } from "../files/PictureViewer";
import { CommentDraftBox, type QueuedComment } from "../files/ReviewCommentsTray";
import { viewedPicture } from "../files/viewed-pictures";
import { focusFree } from "../shell/keep-place";
import { commentOf, leftOf, type Writing } from "./asides";
import type { Changing } from "./change-piece";
import { MAKE_WORDS } from "./make-words";
import {
  cellsOf,
  frontFirst,
  partAt,
  picturePartsQuery,
  type Spot,
  spotOn,
  wholeOf,
} from "./picture-parts";

/** How dark the rest of the picture goes while one part is pointed at, of 255. */
const VEIL = 96;
const MOST_NAMED_KEYS = 12;
const NONE: ReadonlySet<string> = new Set();

export const focusPicture = () =>
  document.querySelector<HTMLElement>("[data-pointed-picture]")?.focus({ preventScroll: true });

/** A new version takes the old one's place, and the focus that went with it. */
const keepFocus = (stage: HTMLElement | null) => {
  if (stage && focusFree(stage.closest("main"))) stage.focus({ preventScroll: true });
};

interface Pointed extends Spot {
  readonly part: number;
}

export function PointedPicture({
  file,
  comments,
  onComment,
  writing,
  onWriting,
  changing,
}: {
  file: ArtifactView;
  comments: readonly QueuedComment[];
  onComment: (comment: QueuedComment) => void;
  /** The comment being written on it, kept by whoever shows it so it outlives the picture. */
  writing: Writing | null;
  onWriting: (writing: Writing | null) => void;
  /** The change under way, whose drafts show in its place. */
  changing: Changing | null;
}) {
  const filesApi = useFilesApi();
  const engine = useEngine();
  const { attach, bytes, failed } = usePicture(
    viewedPicture(filesApi, { id: file.id, name: file.name, mediaType: file.media_type }),
  );
  const parts = useQuery(picturePartsQuery(engine, file.id)).data ?? null;
  const drawing = pictureDraftQuery(
    engine,
    changing?.session ?? null,
    !!changing,
    changing?.earlier ?? NONE,
  );
  const draft = useQuery(drawing).data ?? null;
  const cells = parts ? cellsOf(parts) : [];
  // The part's key that opened the comment, where the keyboard goes back to.
  const opener = useRef<HTMLElement | null>(null);
  const [over, setOver] = useState<Pointed | null>(null);
  const busy = !!changing;
  const nameOf = (part: number) => parts?.names[part - 1] ?? "";
  const writtenOn = writing?.part ? (parts?.names.indexOf(writing.part) ?? -1) + 1 : 0;
  const lit = writtenOn || over?.part || 0;

  const pointed = (event: MouseEvent<HTMLElement>): Pointed => {
    const box = event.currentTarget.getBoundingClientRect();
    const spot = {
      x: Math.min(1, Math.max(0, (event.clientX - box.left) / (box.width || 1))),
      y: Math.min(1, Math.max(0, (event.clientY - box.top) / (box.height || 1))),
    };
    return { ...spot, part: parts ? partAt(parts, cells, spot) : 0 };
  };
  const start = ({ x, y, part }: Pointed, from: HTMLElement | null) => {
    // What was written stays with the thing it was written about.
    for (const left of leftOf(writing)) onComment(left);
    opener.current = from;
    setOver(null);
    onWriting({ file: file.id, x, y, part: nameOf(part), note: "" });
  };
  const close = () => {
    onWriting(null);
    nextFrame(() => (opener.current ? opener.current.focus() : focusPicture()));
  };
  const click = (event: MouseEvent<HTMLElement>) => {
    event.preventDefault();
    if (!busy) start(pointed(event), null);
  };

  if (failed || !bytes)
    return (
      <span className="flex min-h-[280px] items-center justify-center">
        {failed ? (
          <span role="status" className="text-meta text-ink-3">
            {MAKE_WORDS.pictureFailed}
          </span>
        ) : (
          <span
            role="status"
            aria-label={MAKE_WORDS.openingPicture}
            className="flex w-[360px] max-w-full flex-col gap-3"
          >
            <i className="block h-[200px] animate-skeleton rounded-paper bg-paper-3 motion-reduce:animate-none" />
            <i className="block h-3 w-[58%] animate-skeleton rounded-[6px] bg-paper-3 motion-reduce:animate-none" />
          </span>
        )}
      </span>
    );

  return (
    <div className="flex min-w-0 flex-col items-center gap-3">
      <div
        ref={keepFocus}
        tabIndex={-1}
        data-pointed-picture=""
        className={cn("relative w-fit max-w-full outline-none", !busy && "cursor-crosshair")}
        onPointerMove={(event) => setOver(writing || busy ? null : pointed(event))}
        onPointerLeave={() => setOver(null)}
      >
        <img
          ref={attach}
          alt={file.name}
          draggable={false}
          data-piece-picture=""
          onClick={click}
          onContextMenu={click}
          className="block max-h-[max(230px,calc(100dvh-372px))] min-h-[120px] max-w-full rounded-inset object-contain select-none"
        />
        {busy && draft && (
          <img
            alt={MAKE_WORDS.draftAlt}
            data-making-draft={draft.number}
            src={`data:image/jpeg;base64,${draft.jpeg}`}
            className="absolute inset-0 size-full rounded-inset"
          />
        )}
        {parts && lit > 0 && !busy && (
          <Veil parts={parts} cells={cells} lit={wholeOf(parts, lit)} name={nameOf(lit)} />
        )}
        {over && nameOf(over.part) && !writing && <Name spot={over} words={nameOf(over.part)} />}
        {!busy &&
          comments.map((comment, at) =>
            comment.payload.kind === "picture" && comment.payload.file_id === file.id ? (
              <Pin key={comment.id} spot={comment.payload} number={at + 1} />
            ) : null,
          )}
        {writing && !busy && (
          <>
            <Pin spot={writing} number={comments.length + 1} />
            <div
              data-picture-comment=""
              className="absolute z-20 w-[280px] max-w-[80vw] rounded-paper bg-paper-2 shadow-(--shadow-pop)"
              style={{
                ...(writing.x > 0.5
                  ? { right: `calc(${100 - writing.x * 100}% + 18px)` }
                  : { left: `calc(${writing.x * 100}% + 18px)` }),
                ...(writing.y > 0.5
                  ? { bottom: `${100 - writing.y * 100}%` }
                  : { top: `${writing.y * 100}%` }),
              }}
            >
              <CommentDraftBox
                key={`${writing.x}:${writing.y}`}
                targetLabel={writing.part || MAKE_WORDS.thisSpot}
                snippet=""
                written={{ note: writing.note, onNote: (note) => onWriting({ ...writing, note }) }}
                onAdd={(note) => {
                  onComment(commentOf({ ...writing, note }));
                  close();
                }}
                onCancel={() => {
                  if (writing.was) onComment(writing.was);
                  close();
                }}
              />
            </div>
          </>
        )}
      </div>
      {parts && (
        <PartKeys
          parts={parts}
          disabled={busy}
          onLight={(part) => setOver(part && !writing ? { x: 0, y: 0, part } : null)}
          onPick={(part, key) => {
            const spot = spotOn(cells, parts, wholeOf(parts, part));
            if (spot) start({ ...spot, part }, key);
          }}
        />
      )}
    </div>
  );
}

/** Everything but the lit part, darkened: one dot a cell, smoothed as the browser scales it. */
function Veil({
  parts,
  cells,
  lit,
  name,
}: {
  parts: PictureParts;
  cells: readonly number[];
  lit: ReadonlySet<number>;
  name: string;
}) {
  const draw = (canvas: HTMLCanvasElement | null) => {
    const pen = canvas?.getContext("2d");
    if (!pen) return;
    const dots = pen.createImageData(parts.columns, parts.rows);
    cells.forEach((cell, at) => {
      dots.data[at * 4 + 3] = lit.has(cell) ? 0 : VEIL;
    });
    pen.putImageData(dots, 0, 0);
  };
  return (
    <canvas
      ref={draw}
      aria-hidden="true"
      data-lit={name}
      width={parts.columns}
      height={parts.rows}
      className="pointer-events-none absolute inset-0 size-full rounded-inset"
    />
  );
}

function Name({ spot, words }: { spot: Spot; words: string }) {
  // Lit from a key below, there is no pointer to sit beside.
  if (spot.x === 0 && spot.y === 0) return null;
  return (
    <span
      aria-hidden="true"
      className="pointer-events-none absolute z-10 max-w-[200px] -translate-y-[calc(100%+14px)] truncate rounded-[6px] bg-ink px-2.5 py-1 text-faint font-medium text-paper-2"
      style={spot.x > 0.8 ? { right: "4px", top: `${spot.y * 100}%` } : at(spot)}
    >
      {words}
    </span>
  );
}

const at = ({ x, y }: Spot) => ({ left: `${x * 100}%`, top: `${y * 100}%` });

function Pin({ spot, number }: { spot: Spot; number: number }) {
  return (
    <span
      aria-hidden="true"
      data-pin={number}
      className="pointer-events-none absolute z-10 grid size-6 -translate-1/2 place-items-center rounded-full bg-ink text-faint font-medium text-paper-2 tabular-nums ring-2 ring-paper-2"
      style={at(spot)}
    >
      {number}
    </span>
  );
}

/** The parts by name: how the keyboard reaches one, and how anyone finds a small or hidden one.
 * They hold their place while the picture changes, so nothing around them moves. */
function PartKeys({
  parts,
  disabled,
  onLight,
  onPick,
}: {
  parts: PictureParts;
  disabled: boolean;
  onLight: (part: number) => void;
  onPick: (part: number, key: HTMLElement) => void;
}) {
  const [all, setAll] = useState(false);
  const list = useRef<HTMLUListElement>(null);
  const ordered = frontFirst(parts);
  const shown = all ? ordered : ordered.slice(0, MOST_NAMED_KEYS);
  return (
    <ul
      ref={list}
      aria-label={MAKE_WORDS.partsLabel}
      className="m-0 flex max-w-[760px] list-none flex-wrap justify-center gap-1.5 p-0"
    >
      {shown.map((part) => (
        <li key={part}>
          <button
            type="button"
            data-raw="chip"
            disabled={disabled}
            aria-label={MAKE_WORDS.changePart(parts.names[part - 1] ?? "")}
            onPointerEnter={() => onLight(part)}
            onPointerLeave={() => onLight(0)}
            onFocus={() => onLight(part)}
            onBlur={() => onLight(0)}
            onClick={(event) => onPick(part, event.currentTarget)}
            className="inline-flex h-7 items-center rounded-[6px] bg-paper-2 px-3 text-faint font-medium text-ink-2 shadow-(--shadow-line) transition-colors duration-150 hover:text-ink hover:shadow-(--shadow-edge) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:opacity-50"
          >
            {parts.names[part - 1]}
          </button>
        </li>
      ))}
      {shown.length < ordered.length && (
        <li>
          <button
            type="button"
            data-raw="chip"
            disabled={disabled}
            onClick={() => {
              setAll(true);
              nextFrame(() => list.current?.querySelectorAll("button")[MOST_NAMED_KEYS]?.focus());
            }}
            className="inline-flex h-7 items-center rounded-[6px] px-3 text-faint font-medium text-ink-3 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:opacity-50"
          >
            {MAKE_WORDS.moreParts}
          </button>
        </li>
      )}
    </ul>
  );
}
