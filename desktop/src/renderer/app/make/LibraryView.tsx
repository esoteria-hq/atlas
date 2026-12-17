// Unified Library: full-height searchable, categorized library of pieces, apps, files, and links
// with synced pins, multi-select bulk download, rich hover previews, and pagination.
import { use, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { useAllCodingJobs } from "../../api/coding-jobs";
import { EngineContext } from "../../api/engine-context";
import { openFile, useFilesApi } from "../../api/published-files";
import { Icon } from "../../components/icon";
import { Empty, ReadFailed, SectionLabel, Skeleton, Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { useRovingList } from "../../components/use-roving-list";
import { syncTogglePinnedLibrary, usePinnedLibrary } from "../../store/sync-state";
import { downloadBatch, type DownloadableItem } from "../files/download";
import type { GalleryRead } from "./Gallery";
import {
  buildLibraryItems,
  filterLibraryItems,
  LIBRARY_PAGE_SIZE,
  LIBRARY_TABS,
  type LibraryItem,
  libraryShelvesOf,
  type LibrarySiteInput,
  type LibraryTab,
  paginateLibraryItems,
} from "./library-items";
import { LibraryTile } from "./LibraryTile";
import type { MadeHere } from "./made-here";
import { MAKE_WORDS } from "./make-words";
import { GRID } from "./PieceTile";
import type { Piece } from "./pieces";
import { newestOf, projectsOf, siteFileIds, stateWords } from "./sites/sites";

export function LibraryView({
  read,
  onRetry,
  files,
  madeHere,
  now,
  onOpenPiece,
  onOpenApp,
}: {
  read: GalleryRead;
  onRetry: () => void;
  files: readonly ArtifactView[];
  madeHere: readonly MadeHere[];
  now: number;
  onOpenPiece: (piece: Piece) => void;
  onOpenApp: (siteName: string) => void;
}) {
  const engine = use(EngineContext);
  const filesApi = useFilesApi();
  const jobs = useAllCodingJobs();
  const projects = jobs ? projectsOf(jobs) : [];
  const siteFiles = projects.length > 0 ? siteFileIds(projects) : null;
  const siteInputs: LibrarySiteInput[] = projects.map((project) => {
    const newest = newestOf(project);
    const state = newest ? stateWords(newest) : null;
    return {
      name: project.name,
      at: (newest?.started_at ?? 0) * 1000,
      subtitle: state ? `App · ${state}` : "App",
      visibility: newest?.pull_request ? "Shared" : "Private",
    };
  });

  const [tab, setTab] = useState<LibraryTab>("all");
  const [query, setQuery] = useState("");
  const [visibleCount, setVisibleCount] = useState(LIBRARY_PAGE_SIZE);
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<string>>(new Set());
  const [downloading, setDownloading] = useState(false);

  const { ref: gridRef, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ columns: true });
  const pinnedIds = usePinnedLibrary();
  const pinnedSet = new Set(pinnedIds);

  const allItems = buildLibraryItems({
    files,
    madeHere,
    siteNames: siteInputs,
    siteFileIds: siteFiles,
  });
  const filtered = filterLibraryItems(allItems, tab, query);
  const pinnedItems = filtered.filter((item) => pinnedSet.has(item.id));
  const unpinnedItems = filtered.filter((item) => !pinnedSet.has(item.id));
  const { shown: shownUnpinned, remaining } = paginateLibraryItems(unpinnedItems, visibleCount);
  const shelves = libraryShelvesOf(shownUnpinned, now);

  const visibleItems: LibraryItem[] = [...pinnedItems, ...shownUnpinned];
  const downloadableVisible = visibleItems.filter(
    (item): item is Extract<LibraryItem, { kind: "piece" }> => item.kind === "piece",
  );
  const selectedDownloadable = downloadableVisible.filter((item) => selectedIds.has(item.id));
  const anySelected = selectedDownloadable.length > 0;

  const pickTab = (next: LibraryTab) => {
    setTab(next);
    setVisibleCount(LIBRARY_PAGE_SIZE);
    setSelectedIds(new Set());
  };

  const changeQuery = (next: string) => {
    setQuery(next);
    setVisibleCount(LIBRARY_PAGE_SIZE);
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectVisible = () => {
    setSelectedIds(new Set(downloadableVisible.map((item) => item.id)));
  };

  const clearSelection = () => {
    setSelectedIds(new Set());
  };

  const runBatchDownload = async () => {
    const chosenPieces = anySelected ? selectedDownloadable : downloadableVisible;
    const chosen: DownloadableItem[] = chosenPieces.flatMap((item) => {
      const face = item.piece.versions[0];
      return face ? [openFile(face)] : [];
    });
    if (chosen.length === 0) return;
    setDownloading(true);
    await downloadBatch(filesApi, chosen, "Atlas Library").catch(() => null);
    setDownloading(false);
  };

  const emptyMessage = query.trim()
    ? MAKE_WORDS.libraryNoSearchMatch
    : tab !== "all"
      ? MAKE_WORDS.libraryEmptyTab
      : MAKE_WORDS.libraryEmpty;

  return (
    <section
      aria-label={MAKE_WORDS.libraryLabel}
      data-library-view=""
      className="flex min-h-0 flex-1 flex-col gap-5"
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SearchField
            value={query}
            onValue={changeQuery}
            placeholder={MAKE_WORDS.librarySearchPlaceholder}
            label={MAKE_WORDS.librarySearchPlaceholder}
            className="w-full max-w-[360px]"
            end={
              query ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-xs"
                  aria-label="Clear library search"
                  onClick={() => changeQuery("")}
                >
                  <Icon name="x" size="xs" />
                </Button>
              ) : undefined
            }
          />
          {downloadableVisible.length > 0 && (
            <div className="flex flex-wrap items-center gap-2" data-library-bulk-bar="">
              {selectedDownloadable.length < downloadableVisible.length && (
                <Button type="button" variant="ghost" size="sm" onClick={selectVisible}>
                  Select visible
                </Button>
              )}
              {anySelected && (
                <Button type="button" variant="ghost" size="sm" onClick={clearSelection}>
                  Clear selection
                </Button>
              )}
              <Button
                type="button"
                variant={anySelected ? "primary" : "quiet"}
                size="sm"
                disabled={downloading}
                onClick={() => void runBatchDownload()}
              >
                <Icon name="download" size="xs" />
                {anySelected
                  ? `Download selected (${selectedDownloadable.length})`
                  : `Download all (${downloadableVisible.length})`}
              </Button>
            </div>
          )}
        </div>

        <Tabs
          tabs={LIBRARY_TABS}
          current={tab}
          onPick={pickTab}
          label={MAKE_WORDS.libraryCategoriesLabel}
          fold={false}
          look="keys"
        />
      </div>

      {read === "failed" && allItems.length === 0 ? (
        <ReadFailed what={MAKE_WORDS.readFailed} onRetry={onRetry} />
      ) : read === "loading" && allItems.length === 0 ? (
        <Skeleton rows={3} columns={3} />
      ) : visibleItems.length === 0 ? (
        <Empty inline title={emptyMessage} />
      ) : (
        <div ref={gridRef} onKeyDown={onKeyDown} onFocus={onFocus} className="flex flex-col gap-6">
          {pinnedItems.length > 0 && (
            <section
              className="flex flex-col gap-3"
              aria-label={MAKE_WORDS.pinned}
              data-library-shelf="pinned"
            >
              <SectionLabel as="h2">{MAKE_WORDS.pinned}</SectionLabel>
              <ul className={GRID}>
                {pinnedItems.map((item) => (
                  <LibraryTile
                    key={item.id}
                    item={item}
                    now={now}
                    pinned
                    selected={selectedIds.has(item.id)}
                    anySelected={anySelected}
                    onOpenPiece={onOpenPiece}
                    onOpenApp={onOpenApp}
                    onTogglePin={() => void syncTogglePinnedLibrary(engine, item.id)}
                    onToggleSelect={item.kind === "piece" ? () => toggleSelect(item.id) : undefined}
                  />
                ))}
              </ul>
            </section>
          )}

          {shelves.map((shelf) => (
            <section
              key={shelf.label}
              className="flex flex-col gap-3"
              aria-label={shelf.label}
              data-library-shelf={shelf.label.toLowerCase()}
            >
              <SectionLabel as="h2">{shelf.label}</SectionLabel>
              <ul className={GRID}>
                {shelf.items.map((item) => (
                  <LibraryTile
                    key={item.id}
                    item={item}
                    now={now}
                    pinned={false}
                    selected={selectedIds.has(item.id)}
                    anySelected={anySelected}
                    onOpenPiece={onOpenPiece}
                    onOpenApp={onOpenApp}
                    onTogglePin={() => void syncTogglePinnedLibrary(engine, item.id)}
                    onToggleSelect={item.kind === "piece" ? () => toggleSelect(item.id) : undefined}
                  />
                ))}
              </ul>
            </section>
          ))}

          {remaining > 0 && (
            <div className="flex justify-center pt-2">
              <Button
                type="button"
                variant="quiet"
                size="sm"
                onClick={() => setVisibleCount((count) => count + LIBRARY_PAGE_SIZE)}
              >
                Load older ({remaining} more)
              </Button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
