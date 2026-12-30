// What goes with an open piece, in a column beside it: where it came from and what else there was
// that day, each a small piece that opens as it does on its shelf.
import type { ReactNode } from "react";
import { Icon, type IconName } from "../../../components/icon";
import { cn } from "../../../lib/utils";
import { PieceArt } from "./ShelfPiece";
import type { Lookable } from "./QuickLook";
import "./beside.css";

/** An open piece and its column: side by side while there is room, else the column under it. */
export function WithBeside({ children, beside }: { children: ReactNode; beside: ReactNode }) {
  return (
    <div className="with-beside">
      <div className="flex min-h-0 min-w-0 flex-col">{children}</div>
      <aside aria-label="With it" className="beside">
        {beside}
      </aside>
    </div>
  );
}

export function BesideGroup({
  name,
  className,
  children,
}: {
  name: string;
  className?: string | undefined;
  children: ReactNode;
}) {
  return (
    <section aria-label={name} className={cn("flex flex-col gap-2", className)}>
      <h2 className="m-0 text-meta font-medium text-ink">{name}</h2>
      {children}
    </section>
  );
}

/** One line of the column that goes somewhere, or only says something. */
export function BesideRow({
  icon,
  children,
  line,
  onOpen,
}: {
  icon: IconName;
  children: ReactNode;
  /** Under it: who, when, or why it doesn't open. */
  line?: ReactNode;
  onOpen?: (() => void) | undefined;
}) {
  const words = (
    <>
      <Icon name={icon} size="s" className="mt-0.5 flex-none text-ink-3" />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="line-clamp-2 text-ink [overflow-wrap:anywhere]">{children}</span>
        {line && <span className="truncate text-faint text-ink-3">{line}</span>}
      </span>
      {onOpen && <Icon name="right" size="xs" className="mt-1 flex-none text-ink-3" />}
    </>
  );
  const look = "flex w-full items-start gap-2.5 py-1.5 text-left text-meta leading-[18px]";
  return onOpen ? (
    <button type="button" data-raw="row" onClick={onOpen} className={cn(look, "beside-row")}>
      {words}
    </button>
  ) : (
    <div className={look}>{words}</div>
  );
}

/** How many of a day's other pieces the column has room for. */
const BESIDE_MOST = 6;

/** The other pieces of its day. */
export function BesidePieces({
  name,
  pieces,
  onOpen,
}: {
  name: string;
  pieces: readonly Lookable[];
  onOpen: (id: string) => void;
}) {
  if (pieces.length === 0) return null;
  return (
    <BesideGroup name={name}>
      <ul className="m-0 flex list-none flex-wrap gap-x-4 gap-y-3 p-0">
        {pieces.slice(0, BESIDE_MOST).map((piece) => (
          <li key={piece.id} className="flex">
            <button
              type="button"
              data-raw="tile"
              title={piece.title}
              aria-label={piece.title}
              onClick={() => onOpen(piece.id)}
              className="group flex w-min flex-col gap-1.5 rounded-[6px] text-left outline-offset-4"
            >
              <PieceArt source={piece.source} icon={piece.icon} word={piece.word} height={84} />
              <span className="w-0 min-w-full truncate text-faint text-ink-2">{piece.title}</span>
            </button>
          </li>
        ))}
      </ul>
    </BesideGroup>
  );
}
