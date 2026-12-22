// Unified Library cards (grid view) and rows (list view) in Atlas Brand v6.6 monochrome paper.
import { useRef } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { useFilesApi } from "../../api/published-files";
import { Icon } from "../../components/icon";
import { ROVING_ROW } from "../../components/use-roving-list";
import { agoOf } from "../../lib/time";
import { useNearView } from "../../lib/use-near-view";
import { cn } from "../../lib/utils";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { COVER_AT_REST } from "../make";
import type { UnifiedLibraryItem } from "./library-model";

function thumbnailSrc(raw: string): string {
  return raw.startsWith("data:") || raw.startsWith("http://") || raw.startsWith("https://")
    ? raw
    : `data:image/png;base64,${raw}`;
}

function PictureCover({ file, fallback }: { file: ArtifactView; fallback: string | null }) {
  const filesApi = useFilesApi();
  const box = useRef<HTMLDivElement>(null);
  const near = useNearView(box);
  const { attach, bytes, failed } = usePicture(
    near && !fallback
      ? viewedPicture(filesApi, { id: file.id, name: file.name, mediaType: file.media_type })
      : null,
  );
  if (fallback) {
    return (
      <img
        src={thumbnailSrc(fallback)}
        alt=""
        className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
      />
    );
  }
  return (
    <div ref={box} className="size-full">
      {bytes && !failed ? (
        <img
          ref={attach}
          alt=""
          className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
        />
      ) : (
        <div className="grid size-full place-items-center text-ink-3">
          <Icon name="camera" size="l" />
        </div>
      )}
    </div>
  );
}

function PaperCover({ item }: { item: UnifiedLibraryItem }) {
  if (item.kind === "piece" && item.isPicture && item.piece.versions[0]) {
    return <PictureCover file={item.piece.versions[0]} fallback={item.thumbnail} />;
  }
  if (item.kind === "piece" && item.thumbnail) {
    return (
      <img
        src={thumbnailSrc(item.thumbnail)}
        alt=""
        className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
      />
    );
  }
  return (
    <div className="flex size-full flex-col justify-between p-3.5">
      <div className="flex h-full flex-col gap-2 rounded-inset bg-paper-2 p-3 shadow-line">
        <div className="flex items-center gap-2 text-ink-2">
          <Icon name={item.icon} size="s" />
          <span className="min-w-0 flex-1 truncate text-faint font-medium">{item.kindLabel}</span>
        </div>
        {item.kind === "brief" && item.doc.line ? (
          <p className="m-0 line-clamp-3 text-faint leading-snug text-ink-3">{item.doc.line}</p>
        ) : (
          <div aria-hidden="true" className="mt-1 flex flex-col gap-1.5">
            <span className="h-1.5 w-[86%] rounded-full bg-hair-2" />
            <span className="h-1.5 w-[64%] rounded-full bg-hair" />
            <span className="h-1.5 w-[48%] rounded-full bg-hair" />
          </div>
        )}
      </div>
    </div>
  );
}

interface ItemProps {
  item: UnifiedLibraryItem;
  now: number;
  pinned: boolean;
  selected: boolean;
  anySelected: boolean;
  onOpen: () => void;
  onTogglePin: () => void;
  onToggleSelect?: (() => void) | undefined;
}

export function LibraryCard({
  item,
  now,
  pinned,
  selected,
  anySelected,
  onOpen,
  onTogglePin,
  onToggleSelect,
}: ItemProps) {
  const when = item.at > 0 ? agoOf(new Date(item.at), new Date(now)) : "";
  const pictured = item.kind === "piece" && (item.isPicture || !!item.thumbnail);
  return (
    <li className="group relative min-w-0" data-library-item={item.id}>
      <div
        className={cn(
          "relative flex h-full flex-col overflow-hidden rounded-paper bg-paper-2 shadow-line transition-[box-shadow,transform] duration-150",
          "hover:shadow-edge",
          selected && "ring-2 ring-ink",
        )}
      >
        <button
          type="button"
          data-raw="tile"
          data-roving-row=""
          onClick={onOpen}
          className={cn(
            ROVING_ROW,
            "flex h-full min-w-0 flex-1 flex-col text-left outline-none focus-visible:ring-2 focus-visible:ring-ink",
          )}
        >
          <div className={cn("relative aspect-[16/10] w-full overflow-hidden", COVER_AT_REST)}>
            <PaperCover item={item} />
          </div>
          <div className="flex min-w-0 flex-1 flex-col gap-1 px-3.5 py-3">
            <div className="flex items-center gap-1.5">
              {item.kind === "brief" && item.unread && (
                <span aria-label="Unread" className="size-1.5 flex-none rounded-full bg-ink" />
              )}
              <span className="min-w-0 flex-1 truncate text-body font-medium text-ink">
                {item.title}
              </span>
            </div>
            <div className="mt-auto flex items-center justify-between gap-2 pt-0.5 text-faint text-ink-3">
              <span className="min-w-0 truncate">
                {[pictured ? item.kindLabel : null, item.subtitle, when]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </div>
          </div>
        </button>

        {onToggleSelect && (
          <button
            type="button"
            data-raw="chip"
            aria-label={selected ? `Deselect ${item.title}` : `Select ${item.title}`}
            aria-pressed={selected}
            onClick={(event) => {
              event.stopPropagation();
              onToggleSelect();
            }}
            className={cn(
              "absolute top-2.5 left-2.5 grid size-6 place-items-center rounded-full border border-hair-2 bg-paper-2 text-ink shadow-line transition-opacity",
              selected || anySelected
                ? "opacity-100"
                : "opacity-0 group-focus-within:opacity-100 group-hover:opacity-100",
              selected && "border-ink bg-ink text-paper-2",
            )}
          >
            {selected && <Icon name="check" size="xs" />}
          </button>
        )}

        <button
          type="button"
          data-raw="chip"
          aria-label={pinned ? `Unpin ${item.title}` : `Pin ${item.title}`}
          aria-pressed={pinned}
          onClick={(event) => {
            event.stopPropagation();
            onTogglePin();
          }}
          className={cn(
            "absolute top-2.5 right-2.5 grid size-6 place-items-center rounded-full border border-hair-2 bg-paper-2 text-ink-2 shadow-line transition-opacity",
            pinned
              ? "border-ink bg-ink text-paper-2 opacity-100"
              : "opacity-0 group-focus-within:opacity-100 group-hover:opacity-100",
          )}
        >
          <Icon name="pin" size="xs" />
        </button>
      </div>
    </li>
  );
}

export function LibraryRow({
  item,
  now,
  pinned,
  selected,
  anySelected,
  onOpen,
  onTogglePin,
  onToggleSelect,
}: ItemProps) {
  const when = item.at > 0 ? agoOf(new Date(item.at), new Date(now)) : "";
  return (
    <li
      data-library-item={item.id}
      className={cn(
        "group flex items-center gap-2.5 border-b border-hair px-3 py-2.5 last:border-b-0 hover:bg-paper",
        selected && "bg-paper",
      )}
    >
      {onToggleSelect && (
        <button
          type="button"
          data-raw="chip"
          aria-label={selected ? `Deselect ${item.title}` : `Select ${item.title}`}
          aria-pressed={selected}
          onClick={onToggleSelect}
          className={cn(
            "grid size-5 flex-none place-items-center rounded-full border border-hair-2 bg-paper-2 text-ink transition-opacity",
            selected || anySelected
              ? "opacity-100"
              : "opacity-40 group-focus-within:opacity-100 group-hover:opacity-100",
            selected && "border-ink bg-ink text-paper-2",
          )}
        >
          {selected && <Icon name="check" size="xs" />}
        </button>
      )}
      <button
        type="button"
        data-raw="row"
        data-roving-row=""
        onClick={onOpen}
        className={cn(
          ROVING_ROW,
          "flex min-w-0 flex-1 items-center gap-3 text-left outline-none focus-visible:underline",
        )}
      >
        <span className="grid size-7 flex-none place-items-center rounded-inset bg-paper text-ink-2 shadow-line">
          <Icon name={item.icon} size="xs" />
        </span>
        <span className="flex min-w-0 flex-1 items-center gap-2">
          {item.kind === "brief" && item.unread && (
            <span aria-label="Unread" className="size-1.5 flex-none rounded-full bg-ink" />
          )}
          <span className="min-w-0 truncate text-body font-medium text-ink">{item.title}</span>
        </span>
        <span className="hidden min-w-0 max-w-[200px] truncate text-faint text-ink-3 sm:inline">
          {item.subtitle}
        </span>
        <span className="chip flex-none">{item.kindLabel}</span>
        {when && <span className="w-16 flex-none text-right text-faint text-ink-3">{when}</span>}
      </button>
      <button
        type="button"
        data-raw="chip"
        aria-label={pinned ? `Unpin ${item.title}` : `Pin ${item.title}`}
        aria-pressed={pinned}
        onClick={onTogglePin}
        className={cn(
          "grid size-6 flex-none place-items-center rounded-full text-ink-3 hover:bg-paper-3 hover:text-ink",
          pinned && "text-ink",
        )}
      >
        <Icon name="pin" size="xs" />
      </button>
    </li>
  );
}
