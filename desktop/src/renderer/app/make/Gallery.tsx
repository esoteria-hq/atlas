// What Atlas made: the kind control, Today and Earlier, and the grid of pieces.
import { use, useEffect, useState } from "react";
import { EngineContext } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { Empty, ReadFailed, SectionLabel, SKELETON_AFTER_MS, Tabs } from "../../components/page";
import { SearchField } from "../../components/ui/search-field";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { useRovingList } from "../../components/use-roving-list";
import { after } from "../../lib/timers";
import { togglePinnedIds, usePinnedLibrary } from "../../store/sync-state";
import { areaLabel } from "../work";
import type { MadeHere } from "./made-here";
import { MAKE_WORDS } from "./make-words";
import { MakingTile } from "./MakingTile";
import { GRID, PieceTile, TileCell } from "./PieceTile";
import { SitesShelf, useSiteFiles } from "./sites";
import {
  type AreaFilter,
  areaFiltersFor,
  bySize,
  type Filter,
  filtered,
  filteredByArea,
  filtersFor,
  MANY_PIECES,
  type Piece,
  searched,
  shelvesOf,
  pinIdsOf,
} from "./pieces";

export type GalleryRead = "loading" | "failed" | "ready";

export function Gallery({
  read,
  onRetry,
  pieces: allPieces,
  waiting,
  warning,
  now,
  onOpen,
  onEnded,
  onTryAgain,
  onDismiss,
}: {
  read: GalleryRead;
  onRetry: () => void;
  pieces: readonly Piece[];
  waiting: readonly MadeHere[];
  warning: boolean;
  now: number;
  onOpen: (piece: Piece) => void;
  onEnded: (id: string) => Promise<unknown>;
  onTryAgain: (made: MadeHere, past?: string) => void;
  onDismiss: (made: MadeHere) => void;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const [areaFilter, setAreaFilter] = useState<AreaFilter>("all");
  const [find, setFind] = useState("");
  const [manage, setManage] = useState(false);
  const waitingIds = waiting.map((made) => made.id).join(" ");
  const [lastWaiting, setLastWaiting] = useState(waitingIds);
  const [arrived, setArrived] = useState<ReadonlySet<string>>(new Set());
  if (lastWaiting !== waitingIds) {
    const now = new Set(waiting.map((made) => made.id));
    setArrived(new Set(lastWaiting.split(" ").filter((id) => id && !now.has(id))));
    setLastWaiting(waitingIds);
  }
  const { ref: gridRef, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ columns: true });
  const siteFiles = useSiteFiles();
  const pieces = siteFiles
    ? allPieces.filter((piece) => !piece.versions.some((file) => siteFiles.has(file.id)))
    : allPieces;
  const many = pieces.length > MANY_PIECES;
  const searchable = pieces.length >= 4;
  const areaChoices = areaFiltersFor(pieces);
  const shownArea: AreaFilter = areaChoices.includes(areaFilter) ? areaFilter : "all";
  const areaOptionLabel = (key: AreaFilter) =>
    key === "all" ? MAKE_WORDS.allAreas : areaLabel(key);
  const activeAreaLabel = areaOptionLabel(shownArea);
  const byArea = filteredByArea(pieces, shownArea);
  const offered = filtersFor(byArea);
  const shown = offered.some((one) => one.key === filter) ? filter : "all";
  const engine = use(EngineContext);
  const pinnedLibrary = usePinnedLibrary();
  const pinnedSet = new Set(pinnedLibrary);
  const isPinned = (piece: Piece) => pinIdsOf(piece).some((id) => pinnedSet.has(id));
  const picked = searched(filtered(byArea, shown), searchable ? find : "");
  const pinnedPieces = picked.filter(isPinned);
  const unpinnedPieces =
    pinnedPieces.length > 0 ? picked.filter((piece) => !isPinned(piece)) : picked;
  const baseShelves = manage
    ? unpinnedPieces.length > 0
      ? [{ label: MAKE_WORDS.earlier, pieces: bySize(unpinnedPieces) }]
      : []
    : shelvesOf(unpinnedPieces, now, many);
  const shelves =
    pinnedPieces.length > 0
      ? [{ label: MAKE_WORDS.pinned, pieces: pinnedPieces }, ...baseShelves]
      : baseShelves;

  if (read === "failed" && !pieces.length)
    return <ReadFailed what={MAKE_WORDS.readFailed} onRetry={onRetry} />;
  if (read === "loading" && !pieces.length && !waiting.length) return <LoadingTiles />;
  if (!pieces.length && !waiting.length)
    return (
      <div className="flex flex-col gap-6">
        <SitesShelf now={now} />
        <Empty inline title={MAKE_WORDS.empty} />
      </div>
    );

  return (
    <section aria-label={MAKE_WORDS.galleryLabel} className="flex flex-col gap-6">
      {(searchable || offered.length > 0 || areaChoices.length > 0) && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {offered.length > 0 && (
              <Tabs
                tabs={offered}
                current={shown}
                onPick={setFilter}
                label={MAKE_WORDS.kindsLabel}
                moreLabel={MAKE_WORDS.moreKinds}
              />
            )}
            {areaChoices.length > 0 && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    aria-label={MAKE_WORDS.areaFilterLabel}
                  >
                    <span>{activeAreaLabel}</span>
                    <Icon name="down" size="xs" className="text-ink-3" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start" aria-label={MAKE_WORDS.areaFilterLabel}>
                  <DropdownMenuRadioGroup
                    value={shownArea}
                    onValueChange={(value) => {
                      const pickedArea = areaChoices.find((one) => one === value);
                      if (pickedArea) setAreaFilter(pickedArea);
                    }}
                  >
                    {areaChoices.map((one) => (
                      <DropdownMenuRadioItem key={one} value={one}>
                        {areaOptionLabel(one)}
                      </DropdownMenuRadioItem>
                    ))}
                  </DropdownMenuRadioGroup>
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
          {searchable && (
            <SearchField
              value={find}
              onValue={setFind}
              placeholder="Find a piece"
              label="Find a piece"
              className="w-full max-w-[260px]"
            />
          )}
        </div>
      )}
      <div ref={gridRef} onKeyDown={onKeyDown} onFocus={onFocus} className="flex flex-col gap-6">
        {waiting.length > 0 && (
          <ul className={GRID} aria-label={MAKE_WORDS.today}>
            {waiting.map((made, i) => (
              <MakingTile
                key={made.id}
                made={made}
                lit={i === 0}
                onEnded={onEnded}
                onTryAgain={onTryAgain}
                onDismiss={onDismiss}
              />
            ))}
          </ul>
        )}
        <SitesShelf now={now} />
        {shelves.map((shelf) => (
          <section key={shelf.label} className="flex flex-col gap-3" aria-label={shelf.label}>
            <SectionLabel as="h2">{shelf.label}</SectionLabel>
            <ul className={GRID}>
              {shelf.pieces.map((piece) => (
                <PieceTile
                  key={piece.id}
                  piece={piece}
                  now={now}
                  showSize={manage}
                  onOpen={onOpen}
                  arrived={!!piece.made && arrived.has(piece.made.id)}
                  pinned={isPinned(piece)}
                  onTogglePin={() => void togglePinnedIds(engine, pinIdsOf(piece))}
                />
              ))}
            </ul>
          </section>
        ))}
      </div>
      {warning && (
        <p className="m-0 flex flex-wrap items-center gap-3 text-body text-ink">
          {MAKE_WORDS.spaceNearlyFull}
          <Button
            variant="ghost"
            size="sm"
            aria-pressed={manage}
            onClick={() => setManage(!manage)}
          >
            {MAKE_WORDS.manage}
          </Button>
        </p>
      )}
    </section>
  );
}

function LoadingTiles() {
  const [shown, setShown] = useState(false);
  useEffect(() => after(SKELETON_AFTER_MS, () => setShown(true)), []);
  return (
    <ul aria-busy="true" aria-label="Loading" data-skeleton="" className={GRID}>
      {shown &&
        [0, 1, 2, 3].map((cell) => (
          <li key={cell}>
            <TileCell className="animate-skeleton bg-paper-3 motion-reduce:animate-none">
              {null}
            </TileCell>
          </li>
        ))}
    </ul>
  );
}
