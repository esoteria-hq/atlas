// A thing on the shelf, shown as what it is and from what it holds: a page by its first lines, a
// deck by its first slide, a sheet by its cells, an app by its window, a recording by its record.
// Until its words are read, or where it has none, lines of them stand in dots (`TextLines`). It
// lies whole on a tray and rises under the pointer. Its name is never on it but under it
// (`CoverFoot`), in the same place for every kind.
import type { ReactNode } from "react";
import { Icon, type IconName } from "../../components/icon";
import { cn } from "../../lib/utils";
import type { Opening } from "./cover-words";
import type { PieceKind } from "./kinds";
import { TextLines } from "./TextLines";

type CoverShape = PieceKind | "app" | "link";

/** The tray a cover lies on: Make's 4:3 cell, a step below the page. */
export const TRAY =
  "@container relative block aspect-[4/3] w-full overflow-hidden rounded-[14px] bg-paper";

const RISES =
  "transition-transform duration-[220ms] ease-paper motion-safe:group-hover:-translate-y-1 motion-reduce:transition-none";
/** A paper on the tray: its own surface and shadow (`.leaf`). */
const PAPER = "leaf flex flex-col overflow-hidden rounded-[6px] text-ink";
const HEAD = "font-display text-body leading-[1.25] [overflow-wrap:anywhere]";

export function Cover({
  shape,
  icon,
  opening = null,
  rows = null,
}: {
  shape: CoverShape;
  icon: IconName;
  /** Its own first words, once they are read. */
  opening?: Opening | null | undefined;
  /** A sheet's own first cells, once they are read. */
  rows?: readonly (readonly string[])[] | null | undefined;
}) {
  return (
    <span
      aria-hidden="true"
      data-cover=""
      data-tile-visual=""
      data-cover-art={rows ? "sheet" : shape}
      className="absolute inset-0 block"
    >
      {rows || shape === "sheet" ? (
        <Cells rows={rows ?? []} />
      ) : shape === "deck" ? (
        <Slides opening={opening} />
      ) : shape === "canvas" || shape === "app" ? (
        <Window opening={opening} bar={shape === "app"} icon={icon} />
      ) : shape === "audio" ? (
        <Record icon={icon} />
      ) : shape === "video" || shape === "picture" ? (
        <Frame icon={icon} />
      ) : (
        <PageOf opening={opening}>{shape === "link" && <Icon name={icon} size="l" />}</PageOf>
      )}
    </span>
  );
}

/** A page standing on the tray, its first line set as its heading. */
function PageOf({ opening, children }: { opening: Opening | null; children?: ReactNode }) {
  return (
    <span className={cn("absolute inset-x-[16%] top-[11%] bottom-0 block", RISES)}>
      <span className={cn(PAPER, "size-full rounded-b-none px-3.5 pt-3.5")}>
        {children && <span className="mb-2 flex text-ink-2">{children}</span>}
        {opening ? (
          <span className={cn(HEAD, "line-clamp-3 flex-none")}>{opening.head}</span>
        ) : (
          <TextLines headed lines={[0.62, 0.94, 1, 0.86, 0.97, 0.9, 1, 0.54]} />
        )}
        {opening && opening.lines.length > 0 && (
          <span className="mt-2 line-clamp-4 flex-none text-label leading-[1.45] whitespace-pre-line text-ink-2">
            {opening.lines.join("\n")}
          </span>
        )}
      </span>
    </span>
  );
}

/** A deck: its first slide, two more behind it. */
function Slides({ opening }: { opening: Opening | null }) {
  return (
    <span className="absolute inset-x-[9%] top-[18%] block aspect-video">
      <span className="leaf absolute inset-x-[9%] -top-3 bottom-3 rounded-[6px]" />
      <span className="leaf absolute inset-x-[4.5%] -top-1.5 bottom-1.5 rounded-[6px]" />
      <span
        className={cn(
          "absolute inset-0 flex flex-col justify-end overflow-hidden rounded-[6px] bg-ink p-3.5 text-paper-2 shadow-(--shadow-raise)",
          RISES,
        )}
      >
        {opening ? (
          <span className={cn(HEAD, "line-clamp-3 text-row")}>{opening.head}</span>
        ) : (
          <TextLines headed lines={[0.7, 0.44]} />
        )}
        {opening?.lines[0] && (
          <span className="mt-1 truncate text-label opacity-75">{opening.lines[0]}</span>
        )}
      </span>
    </span>
  );
}

const COLUMNS = 4;
const SHEET_ROWS = 6;
const FIGURE = /^[-+]?[$€£]?\s?[\d.,]+%?$/;

/** A sheet of its own first cells, a figure at its cell's right end. */
function Cells({ rows }: { rows: readonly (readonly string[])[] }) {
  const columns = Math.min(COLUMNS, Math.max(3, ...rows.map((row) => row.length)));
  // Nothing under its headings yet: each cell holds a stroke of dots.
  const bare = rows.length < 2;
  const cell = "flex h-[21px] min-w-0 items-center border-hair-2 px-1";
  return (
    <span className={cn("absolute inset-x-[5%] top-[12%] block", RISES)}>
      <span
        className={cn(PAPER, "grid text-label leading-none text-ink-2")}
        style={{ gridTemplateColumns: `1.15fr repeat(${columns - 1}, minmax(0, 1fr))` }}
      >
        {Array.from({ length: SHEET_ROWS }, (_, r) =>
          Array.from({ length: columns }, (_, c) => {
            const words = rows[r]?.[c] ?? "";
            return (
              <span
                key={`${r}:${c}`}
                className={cn(
                  cell,
                  r > 0 && "border-t",
                  c > 0 && "border-l",
                  r === 0 && "bg-paper font-medium text-ink",
                  r > 0 && FIGURE.test(words) && "justify-end",
                )}
              >
                {bare && !words ? (
                  <TextLines
                    lines={[(c === 0 ? 0.86 : 0.5) - ((r * 3 + c * 5) % 4) * 0.08]}
                    className="mt-1"
                  />
                ) : (
                  <span className="truncate">{words}</span>
                )}
              </span>
            );
          }),
        )}
      </span>
    </span>
  );
}

/** A Canvas, or an app with its bar. */
function Window({ opening, bar, icon }: { opening: Opening | null; bar: boolean; icon: IconName }) {
  return (
    <span className={cn("absolute inset-x-[9%] top-[13%] bottom-[13%] block", RISES)}>
      <span className={cn(PAPER, "size-full rounded-[10px]")}>
        {bar && (
          <span className="flex flex-none items-center border-b border-hair-2 bg-paper px-2.5 py-1.5">
            <span className="h-3.5 flex-1 rounded-full bg-paper-2" />
          </span>
        )}
        <span className="flex min-h-0 flex-1 flex-col items-start justify-between gap-2 p-3.5">
          {opening ? (
            <span className={cn(HEAD, "line-clamp-2")}>{opening.head}</span>
          ) : (
            <TextLines headed lines={[0.58, 0.96, 0.82]} />
          )}
          <Icon name={icon} size="l" className="text-ink-3" />
        </span>
      </span>
    </span>
  );
}

/** A picture or a clip that can't be drawn here: its frame. */
function Frame({ icon }: { icon: IconName }) {
  return (
    <span className="absolute inset-0 grid place-items-center">
      <span
        className={cn(
          "grid aspect-video w-[78%] place-items-center rounded-[10px] bg-ink text-paper-2 shadow-(--shadow-raise)",
          RISES,
        )}
      >
        <Icon name={icon} size="xl" solid />
      </span>
    </span>
  );
}

/** A record: its grooves, and its label. */
function Record({ icon }: { icon: IconName }) {
  return (
    <span className="absolute inset-0 grid place-items-center">
      <span
        className={cn(
          "grid aspect-square h-[78%] place-items-center rounded-full bg-ink text-ink shadow-(--shadow-raise)",
          RISES,
        )}
        style={{
          backgroundImage:
            "repeating-radial-gradient(circle, transparent 0 4px, color-mix(in srgb, var(--color-paper-2) 22%, transparent) 4px 5px)",
        }}
      >
        <span className="grid size-11 place-items-center rounded-full bg-paper-2">
          <Icon name={icon} size="s" />
        </span>
      </span>
    </span>
  );
}

/** Under every cover, in one place: its kind's icon and its name. */
export function CoverFoot({
  icon,
  title,
  mark,
}: {
  icon: IconName;
  title: string;
  /** Before its name: that it is unread. */
  mark?: ReactNode;
}) {
  return (
    <span data-tile-caption="" className="flex h-9 min-w-0 items-center gap-2 px-1">
      <Icon name={icon} size="s" className="flex-none text-ink-3" />
      <span className="min-w-0 truncate text-meta font-medium text-ink">{title}</span>
      {mark}
    </span>
  );
}

/** When it was made, on its tray while the pointer or focus is on it. */
export function CoverWhen({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <span
      data-cover-when=""
      className="absolute bottom-2 left-2 rounded-[6px] bg-paper-2 px-2 py-0.5 text-label font-medium text-ink-2 opacity-0 shadow-(--shadow-card) transition-opacity duration-150 group-hover:opacity-100 group-focus-visible:opacity-100"
    >
      {children}
    </span>
  );
}
