// The Library's pieces on the shelf and its rows in the list. On the shelf a piece is itself, its
// name under it; its keys (choose it, look, pin it) show while the hand or focus is on it.
import type { ReactNode } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { agoIn, inWeek, shortWhenIn } from "../../lib/shelf-days";
import { clockIn } from "../../lib/time";
import { cn } from "../../lib/utils";
import { kindName } from "../documents";
import { fileWord } from "../files/file-words";
import { appFacts, type Letters, lightOf, ShelfPiece } from "../make";
import { besideMeeting, isUnread, sourceOf, type UnifiedLibraryItem } from "./library-model";
import { ShelfRow } from "./ShelfRow";

const kindOf = (item: UnifiedLibraryItem) =>
  item.kind === "brief" ? kindName(item.doc) : item.kindLabel;

/** What to say on it where there is nothing of it to show. */
export const wordOf = (item: UnifiedLibraryItem) =>
  item.kind === "link"
    ? item.domain
    : item.kind === "piece" && (item.tab === "files" || item.tab === "docs")
      ? fileWord(item.piece.versions[0]?.name ?? "")
      : kindOf(item);

/** What is known of it, where the quick look has nothing of it to show. */
export function factsOf(
  item: UnifiedLibraryItem,
  now: number,
  zone: string | undefined,
): readonly string[] {
  if (item.kind === "app") return appFacts(item.project, now, zone);
  const kind = item.kind === "link" ? item.subtitle : `${kindOf(item)} · ${item.subtitle}`;
  return [kind, ...(item.at > 0 ? [agoIn(item.at, now, zone)] : [])];
}

interface ItemProps {
  item: UnifiedLibraryItem;
  now: number;
  /** The user's own. */
  zone: string | undefined;
  pinned: boolean;
  selected: boolean;
  anySelected: boolean;
  onOpen: () => void;
  onTogglePin: () => void;
  onToggleSelect?: (() => void) | undefined;
}

const lettersOf = ({
  onTogglePin,
  onToggleSelect,
}: Pick<ItemProps, "onTogglePin" | "onToggleSelect">): Letters => ({
  p: onTogglePin,
  ...(onToggleSelect && { x: onToggleSelect }),
});

const nameOf = (item: UnifiedLibraryItem) =>
  [item.title, kindOf(item), isUnread(item) ? "unread" : null].filter(Boolean).join(", ");

const KEY =
  "grid size-7 place-items-center rounded-[10px] bg-paper-2 text-ink shadow-(--shadow-card) transition-opacity duration-150";
const ON_HOVER = "opacity-0 group-focus-within/item:opacity-100 group-data-held/item:opacity-100";

/** The keys on a cover and on a row: choose it, pin it. */
function SelectKey({
  item,
  selected,
  className,
  onToggle,
}: {
  item: UnifiedLibraryItem;
  selected: boolean;
  className: string;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      tabIndex={-1}
      data-raw="chip"
      title={selected ? "Deselect (X)" : "Select (X)"}
      aria-label={selected ? `Deselect ${item.title}` : `Select ${item.title}`}
      aria-pressed={selected}
      onClick={(event) => {
        event.stopPropagation();
        onToggle();
      }}
      className={cn(KEY, selected && "bg-ink text-paper-2 ring-2 ring-paper-2", className)}
    >
      <Icon name="check" size="xs" className={selected ? undefined : "text-ink-3"} />
    </button>
  );
}

function PinKey({
  item,
  pinned,
  className,
  onToggle,
}: {
  item: UnifiedLibraryItem;
  pinned: boolean;
  className: string;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      tabIndex={-1}
      data-raw="chip"
      title={pinned ? "Unpin (P)" : "Pin (P)"}
      aria-label={pinned ? `Unpin ${item.title}` : `Pin ${item.title}`}
      aria-pressed={pinned}
      onClick={(event) => {
        event.stopPropagation();
        onToggle();
      }}
      className={cn(KEY, className)}
    >
      <Icon name="pin" size="xs" solid={pinned} />
    </button>
  );
}

const Beside = ({ children }: { children: ReactNode }) => (
  <span className="truncate text-faint leading-4 text-ink-3">{children}</span>
);

export function LibraryCard({
  item,
  now,
  zone,
  pinned,
  selected,
  anySelected,
  lifted,
  onOpen,
  onLook,
  onTogglePin,
  onToggleSelect,
}: ItemProps & {
  /** It is up in the quick look. */
  lifted: boolean;
  onLook: () => void;
}) {
  const when = item.at > 0 ? agoIn(item.at, now, zone) : "";
  return (
    <ShelfPiece
      source={sourceOf(item)}
      icon={item.icon}
      title={item.title}
      word={wordOf(item)}
      label={nameOf(item)}
      description={[item.subtitle, when].filter(Boolean).join(", ")}
      unread={isUnread(item)}
      selected={selected}
      lifted={lifted}
      onOpen={onOpen}
      data={{ "data-library-item": item.id, "data-look": item.id }}
      note={besideMeeting(item) && <Beside>{besideMeeting(item)}</Beside>}
      letters={lettersOf({ onTogglePin, onToggleSelect })}
      button={{ "data-roving-row": "" }}
      keys={
        <>
          {onToggleSelect && (
            <SelectKey
              item={item}
              selected={selected}
              onToggle={onToggleSelect}
              className={cn(
                "absolute bottom-[calc(var(--name)+8px)] left-2",
                !selected && !anySelected && ON_HOVER,
              )}
            />
          )}
          <span className="absolute right-2 bottom-[calc(var(--name)+8px)] flex gap-1">
            <button
              type="button"
              tabIndex={-1}
              data-raw="chip"
              aria-label={`Look at ${item.title}`}
              title="Look (Space)"
              onClick={onLook}
              className={cn(KEY, ON_HOVER)}
            >
              <Icon name="eye" size="xs" />
            </button>
            <PinKey
              item={item}
              pinned={pinned}
              onToggle={onTogglePin}
              className={cn(!pinned && ON_HOVER)}
            />
          </span>
        </>
      }
    />
  );
}

/** Its keys in the quick look: pin it, and download it where it is a file. */
export function LookKeys({
  item,
  pinned,
  onTogglePin,
  onDownload,
}: Pick<ItemProps, "item" | "pinned" | "onTogglePin"> & { onDownload?: (() => void) | undefined }) {
  return (
    <>
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={pinned ? `Unpin ${item.title}` : `Pin ${item.title}`}
        aria-pressed={pinned}
        onClick={onTogglePin}
      >
        <Icon name="pin" size="s" solid={pinned} />
      </Button>
      {onDownload && (
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label={`Download ${item.title}`}
          onClick={onDownload}
        >
          <Icon name="download" size="s" />
        </Button>
      )}
    </>
  );
}

const ON_ROW = "opacity-0 group-focus-within/row:opacity-100 group-hover/row:opacity-100";

export function LibraryRow({
  item,
  now,
  zone,
  pinned,
  selected,
  anySelected,
  onOpen,
  onTogglePin,
  onToggleSelect,
  underDay,
}: ItemProps & {
  /** It stands under its day's name, so only its hour is left to say. */
  underDay: boolean;
}) {
  const when =
    item.at <= 0
      ? ""
      : underDay && inWeek(item.at, now, zone)
        ? clockIn(item.at, zone)
        : shortWhenIn(item.at, now, zone);
  return (
    <ShelfRow
      id={item.id}
      light={lightOf(sourceOf(item), item.icon)}
      icon={item.icon}
      title={item.title}
      line={item.kind === "brief" ? item.doc.line : null}
      from={kindOf(item)}
      when={when}
      unread={isUnread(item)}
      label={nameOf(item)}
      description={[item.subtitle, when].filter(Boolean).join(", ")}
      onOpen={onOpen}
      selected={selected}
      letters={lettersOf({ onTogglePin, onToggleSelect })}
      data={{ "data-library-item": item.id, "data-look": item.id }}
      lead={
        onToggleSelect && (
          <SelectKey
            item={item}
            selected={selected}
            onToggle={onToggleSelect}
            className={cn(
              "absolute top-1/2 left-[7px] -translate-y-1/2",
              !selected && !anySelected && ON_ROW,
            )}
          />
        )
      }
      keys={
        <PinKey
          item={item}
          pinned={pinned}
          onToggle={onTogglePin}
          className={cn("absolute top-1/2 right-3 -translate-y-1/2", !pinned && ON_ROW)}
        />
      }
    />
  );
}
