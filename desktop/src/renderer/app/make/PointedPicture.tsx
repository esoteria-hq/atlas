// An opened picture the user points at: what is under the pointer lights up and says its name, and
// a click there (or a right-click) pins a comment on it.
import { useQuery } from "@tanstack/react-query";
import { type MouseEvent, useState } from "react";
import type { ArtifactView, PictureParts } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { useFilesApi } from "../../api/published-files";
import { cn } from "../../lib/utils";
import { usePicture } from "../files/PictureViewer";
import { CommentDraftBox, type QueuedComment } from "../files/ReviewCommentsTray";
import { viewedPicture } from "../files/viewed-pictures";
import { MAKE_WORDS } from "./make-words";
import { cellsOf, partAt, picturePartsQuery, type Spot, spotOn } from "./picture-parts";

/** How dark the rest of the picture goes while one part is pointed at, of 255. */
const VEIL = 96;
const MOST_NAMED_KEYS = 12;

interface Pointed extends Spot {
  readonly part: number;
}

export function PointedPicture({
  file,
  comments,
  onComment,
  busy,
}: {
  file: ArtifactView;
  comments: readonly QueuedComment[];
  onComment: (comment: QueuedComment) => void;
  busy: boolean;
}) {
  const filesApi = useFilesApi();
  const engine = useEngine();
  const { attach, bytes, failed } = usePicture(
    viewedPicture(filesApi, { id: file.id, name: file.name, mediaType: file.media_type }),
  );
  const parts = useQuery(picturePartsQuery(engine, file.id)).data ?? null;
  const cells = parts ? cellsOf(parts) : [];
  const [over, setOver] = useState<Pointed | null>(null);
  const [draft, setDraft] = useState<Pointed | null>(null);
  const nameOf = (part: number) => parts?.names[part - 1] ?? "";
  const lit = draft?.part || over?.part || 0;

  const pointed = (event: MouseEvent<HTMLElement>): Pointed => {
    const box = event.currentTarget.getBoundingClientRect();
    const spot = {
      x: Math.min(1, Math.max(0, (event.clientX - box.left) / (box.width || 1))),
      y: Math.min(1, Math.max(0, (event.clientY - box.top) / (box.height || 1))),
    };
    return { ...spot, part: parts ? partAt(parts, cells, spot) : 0 };
  };
  const open = (event: MouseEvent<HTMLElement>) => {
    event.preventDefault();
    if (!busy) setDraft(pointed(event));
  };
  const add = (note: string) => {
    if (!draft) return;
    const part = nameOf(draft.part);
    onComment({
      id: crypto.randomUUID(),
      targetLabel: part || MAKE_WORDS.thisSpot,
      snippet: "",
      note,
      payload: { kind: "picture", file_id: file.id, x: draft.x, y: draft.y, part, note },
    });
    setDraft(null);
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
        data-pointed-picture=""
        className={cn("relative w-fit max-w-full", !busy && "cursor-crosshair")}
        onPointerMove={(event) => setOver(draft || busy ? null : pointed(event))}
        onPointerLeave={() => setOver(null)}
      >
        <img
          ref={attach}
          alt={file.name}
          draggable={false}
          data-piece-picture=""
          onClick={open}
          onContextMenu={open}
          className="block max-h-[calc(100dvh-372px)] max-w-full rounded-inset object-contain select-none"
        />
        {parts && lit > 0 && <Veil parts={parts} cells={cells} lit={lit} />}
        {over && nameOf(over.part) && !draft && <Name spot={over} words={nameOf(over.part)} />}
        {comments.map((comment, at) =>
          comment.payload.kind === "picture" && comment.payload.file_id === file.id ? (
            <Pin key={comment.id} spot={comment.payload} number={at + 1} />
          ) : null,
        )}
        {draft && (
          <>
            <Pin spot={draft} number={comments.length + 1} />
            <div
              data-picture-comment=""
              className="absolute z-10 w-[280px] max-w-[80vw] rounded-paper bg-paper-2 shadow-(--shadow-pop)"
              style={{
                ...(draft.x > 0.5
                  ? { right: `calc(${100 - draft.x * 100}% + 18px)` }
                  : { left: `calc(${draft.x * 100}% + 18px)` }),
                ...(draft.y > 0.5
                  ? { bottom: `${100 - draft.y * 100}%` }
                  : { top: `${draft.y * 100}%` }),
              }}
            >
              <CommentDraftBox
                targetLabel={nameOf(draft.part) || MAKE_WORDS.thisSpot}
                snippet=""
                returnAdds
                onAdd={add}
                onCancel={() => setDraft(null)}
              />
            </div>
          </>
        )}
      </div>
      {parts && !busy && (
        <PartKeys
          names={parts.names}
          onLight={(part) => setOver(part ? { x: 0, y: 0, part } : null)}
          onPick={(part) => {
            const spot = spotOn(parts, cells, part);
            if (spot) setDraft({ ...spot, part });
          }}
        />
      )}
    </div>
  );
}

/** Everything but the lit part, darkened: one dot a cell, which the browser smooths as it scales. */
function Veil({
  parts,
  cells,
  lit,
}: {
  parts: PictureParts;
  cells: readonly number[];
  lit: number;
}) {
  const draw = (canvas: HTMLCanvasElement | null) => {
    const pen = canvas?.getContext("2d");
    if (!pen) return;
    const dots = pen.createImageData(parts.columns, parts.rows);
    cells.forEach((cell, at) => {
      dots.data[at * 4 + 3] = cell === lit ? 0 : VEIL;
    });
    pen.putImageData(dots, 0, 0);
  };
  return (
    <canvas
      ref={draw}
      aria-hidden="true"
      data-lit={lit}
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
      className="pointer-events-none absolute z-10 max-w-[200px] -translate-y-[calc(100%+10px)] truncate rounded-full bg-ink px-2.5 py-1 text-faint font-medium text-paper-2"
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
      className="pointer-events-none absolute z-10 grid size-6 -translate-1/2 place-items-center rounded-full bg-ink text-faint font-medium text-paper-2 tabular-nums shadow-[0_0_0_2px_var(--color-paper-2)]"
      style={at(spot)}
    >
      {number}
    </span>
  );
}

/** The parts by name: how the keyboard reaches one, and how anyone finds a small or hidden one. */
function PartKeys({
  names,
  onLight,
  onPick,
}: {
  names: readonly string[];
  onLight: (part: number) => void;
  onPick: (part: number) => void;
}) {
  const [all, setAll] = useState(false);
  const shown = all ? names : names.slice(0, MOST_NAMED_KEYS);
  return (
    <ul
      aria-label={MAKE_WORDS.partsLabel}
      className="m-0 flex max-w-[760px] list-none flex-wrap justify-center gap-1.5 p-0"
    >
      {shown.map((name, place) => (
        <li key={name}>
          <button
            type="button"
            data-raw="chip"
            aria-label={MAKE_WORDS.changePart(name)}
            onPointerEnter={() => onLight(place + 1)}
            onPointerLeave={() => onLight(0)}
            onFocus={() => onLight(place + 1)}
            onBlur={() => onLight(0)}
            onClick={() => onPick(place + 1)}
            className="inline-flex h-7 items-center rounded-full bg-paper-2 px-3 text-faint font-medium text-ink-2 shadow-(--shadow-line) transition-colors duration-150 hover:text-ink hover:shadow-(--shadow-edge) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
          >
            {name}
          </button>
        </li>
      ))}
      {shown.length < names.length && (
        <li>
          <button
            type="button"
            data-raw="chip"
            onClick={() => setAll(true)}
            className="inline-flex h-7 items-center rounded-full px-3 text-faint font-medium text-ink-3 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
          >
            {MAKE_WORDS.moreParts}
          </button>
        </li>
      )}
    </ul>
  );
}
