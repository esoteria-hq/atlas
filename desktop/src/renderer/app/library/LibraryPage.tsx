// Unified Library: one home for all Briefs, Canvases, Docs & Decks, Apps, Media, Files & Links.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAllCodingJobs } from "../../api/coding-jobs";
import { useDocuments } from "../../api/documents";
import { useEngine } from "../../api/engine-context";
import { allPublishedQuery, openFile, useFilesApi } from "../../api/published-files";
import { Icon } from "../../components/icon";
import {
  Empty,
  Page,
  ReadFailed,
  SectionLabel,
  Skeleton,
  type Stat,
  Tabs,
} from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { useRovingList } from "../../components/use-roving-list";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { syncTogglePinnedLibrary, usePinnedLibrary } from "../../store/sync-state";
import { downloadBatch, type DownloadableItem } from "../files/download";
import { GRID, openPiece } from "../make";
import { useScreenMeta } from "../shell/screen-meta";
import { LibraryCard, LibraryRow } from "./LibraryCard";
import {
  buildUnifiedLibrary,
  filterUnifiedLibrary,
  groupIntoShelves,
  LIBRARY_PAGE_SIZE,
  MAKE_NEW_CHIPS,
  UNIFIED_LIBRARY_TABS,
  type UnifiedLibraryItem,
  type UnifiedLibraryTab,
} from "./library-model";

type ViewMode = "grid" | "list";

function openExternalUrl(url: string): void {
  if (typeof window === "undefined") return;
  const links = Reflect.get(window, "atlas") as
    { links?: { open?: (u: string) => void } } | undefined;
  if (typeof links?.links?.open === "function") {
    links.links.open(url);
    return;
  }
  window.open(url, "_blank", "noopener,noreferrer");
}

export function LibraryPage() {
  const engine = useEngine();
  const navigator = useNavigator();
  const filesApi = useFilesApi();
  const now = useNow(60_000);
  useScreenMeta({ crumbs: [["Library"]] });

  const publishedRead = useQuery(allPublishedQuery(engine));
  const documentsRead = useDocuments();
  const jobs = useAllCodingJobs() ?? [];

  const [tab, setTab] = useState<UnifiedLibraryTab>("all");
  const [query, setQuery] = useState("");
  const [view, setView] = useState<ViewMode>("grid");
  const [visibleCount, setVisibleCount] = useState(LIBRARY_PAGE_SIZE);
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<string>>(new Set());
  const [downloading, setDownloading] = useState(false);

  const pinnedIds = usePinnedLibrary();
  const pinnedSet = new Set(pinnedIds);

  const files = publishedRead.data?.files ?? [];
  const docs = documentsRead.data?.documents ?? [];
  const allItems = buildUnifiedLibrary({ files, docs, jobs });
  const filtered = filterUnifiedLibrary(allItems, tab, query);

  const pinnedItems = filtered.filter((item) => pinnedSet.has(item.id));
  const unpinnedItems = filtered.filter((item) => !pinnedSet.has(item.id));
  const shownUnpinned = unpinnedItems.slice(0, visibleCount);
  const remaining = Math.max(0, unpinnedItems.length - shownUnpinned.length);
  const shelves = groupIntoShelves(shownUnpinned, now);
  const visibleItems = [...pinnedItems, ...shownUnpinned];

  const downloadableVisible = visibleItems.filter(
    (item): item is Extract<UnifiedLibraryItem, { kind: "piece" }> => item.kind === "piece",
  );
  const selectedDownloadable = downloadableVisible.filter((item) => selectedIds.has(item.id));
  const anySelected = selectedDownloadable.length > 0;

  const {
    ref: listRef,
    onKeyDown,
    onFocus,
  } = useRovingList<HTMLDivElement>({
    columns: view === "grid",
  });

  const loading = publishedRead.isPending && documentsRead.isPending && allItems.length === 0;
  const bothFailed = publishedRead.isError && documentsRead.isError && allItems.length === 0;

  const totalPinned = allItems.filter((item) => pinnedSet.has(item.id)).length;
  const totalBriefs = allItems.filter((item) => item.kind === "brief").length;
  const stats: Stat[] =
    allItems.length > 0
      ? [
          ["doc", allItems.length, allItems.length === 1 ? "item" : "items"],
          ...(totalPinned > 0 ? ([["pin", totalPinned, "pinned"]] as Stat[]) : []),
          ...(totalBriefs > 0
            ? ([["book", totalBriefs, totalBriefs === 1 ? "brief" : "briefs"]] as Stat[])
            : []),
        ]
      : [];

  const tabs = UNIFIED_LIBRARY_TABS.map((spec) => ({
    ...spec,
    count:
      spec.key === "all"
        ? allItems.length
        : allItems.filter((item) => item.tab === spec.key).length,
  }));

  const pickTab = (next: UnifiedLibraryTab) => {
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

  const openItem = (item: UnifiedLibraryItem) => {
    if (item.kind === "brief") {
      navigator.go("documents", { id: item.doc.id });
      return;
    }
    if (item.kind === "piece") {
      openPiece(navigator, item.piece.id);
      return;
    }
    if (item.kind === "app") {
      navigator.go("make", { tab: `site:${item.siteName}` });
      return;
    }
    openExternalUrl(item.url);
  };

  return (
    <Page
      title="Library"
      measure="wide"
      stats={stats}
      right={
        <Button variant="primary" size="sm" onClick={() => navigator.go("make")}>
          <Icon name="plus" size="xs" />
          Create
        </Button>
      }
    >
      <section
        aria-label="Library"
        data-library-view=""
        className="flex min-h-0 flex-1 flex-col gap-5"
      >
        <div
          aria-label="Make something new"
          className="flex flex-wrap items-center gap-2 rounded-paper bg-paper px-3.5 py-2.5 shadow-line"
        >
          <span className="mr-1 text-faint font-medium text-ink-3">Make new</span>
          {MAKE_NEW_CHIPS.map((chip) => (
            <Button
              key={chip.kind}
              type="button"
              variant="quiet"
              size="sm"
              onClick={() => navigator.go("make", { tab: `kind:${chip.kind}` })}
            >
              <Icon name={chip.icon} size="xs" />
              {chip.label}
            </Button>
          ))}
        </div>

        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <SearchField
              value={query}
              onValue={changeQuery}
              placeholder="Find in library"
              label="Find in library"
              className="w-full max-w-[340px]"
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
            <div className="flex flex-wrap items-center gap-2">
              {downloadableVisible.length > 0 && (
                <div className="flex flex-wrap items-center gap-2" data-library-bulk-bar="">
                  {selectedDownloadable.length < downloadableVisible.length && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setSelectedIds(new Set(downloadableVisible.map((i) => i.id)))}
                    >
                      Select visible
                    </Button>
                  )}
                  {anySelected && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setSelectedIds(new Set())}
                    >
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

              <div
                role="group"
                aria-label="Library view"
                className="inline-flex rounded-[10px] bg-paper p-0.5 shadow-line"
              >
                <button
                  type="button"
                  data-raw="chip"
                  aria-label="Grid view"
                  aria-pressed={view === "grid"}
                  onClick={() => setView("grid")}
                  className={cn(
                    "grid size-7 place-items-center rounded-[6px] text-ink-3 transition-colors",
                    view === "grid" ? "bg-paper-2 text-ink shadow-line" : "hover:text-ink",
                  )}
                >
                  <Icon name="grid" size="xs" />
                </button>
                <button
                  type="button"
                  data-raw="chip"
                  aria-label="List view"
                  aria-pressed={view === "list"}
                  onClick={() => setView("list")}
                  className={cn(
                    "grid size-7 place-items-center rounded-[6px] text-ink-3 transition-colors",
                    view === "list" ? "bg-paper-2 text-ink shadow-line" : "hover:text-ink",
                  )}
                >
                  <Icon name="layers" size="xs" />
                </button>
              </div>
            </div>
          </div>

          <Tabs
            tabs={tabs}
            current={tab}
            onPick={pickTab}
            label="Library categories"
            fold={false}
            look="keys"
          />
        </div>

        {bothFailed ? (
          <ReadFailed
            what="your library"
            busy={publishedRead.isFetching || documentsRead.isFetching}
            onRetry={() => {
              void publishedRead.refetch();
              void documentsRead.refetch();
            }}
          />
        ) : loading ? (
          <Skeleton rows={3} columns={3} />
        ) : visibleItems.length === 0 ? (
          <Empty
            inline
            title={
              query.trim()
                ? `Nothing in your library matches "${query.trim()}".`
                : tab !== "all"
                  ? "Nothing in this category yet."
                  : "Nothing in your library yet. Briefs, decks, canvases, apps, and files Atlas makes will appear here."
            }
          />
        ) : (
          <div
            ref={listRef}
            onKeyDown={onKeyDown}
            onFocus={onFocus}
            className="flex flex-col gap-6"
          >
            {pinnedItems.length > 0 && (
              <section
                className="flex flex-col gap-3"
                aria-label="Pinned"
                data-library-shelf="pinned"
              >
                <SectionLabel as="h2">Pinned</SectionLabel>
                <LibraryShelfItems
                  items={pinnedItems}
                  view={view}
                  now={now}
                  pinned
                  selectedIds={selectedIds}
                  anySelected={anySelected}
                  onOpen={openItem}
                  onTogglePin={(id) => void syncTogglePinnedLibrary(engine, id)}
                  onToggleSelect={toggleSelect}
                />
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
                <LibraryShelfItems
                  items={shelf.items}
                  view={view}
                  now={now}
                  pinned={false}
                  selectedIds={selectedIds}
                  anySelected={anySelected}
                  onOpen={openItem}
                  onTogglePin={(id) => void syncTogglePinnedLibrary(engine, id)}
                  onToggleSelect={toggleSelect}
                />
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
    </Page>
  );
}

function LibraryShelfItems({
  items,
  view,
  now,
  pinned,
  selectedIds,
  anySelected,
  onOpen,
  onTogglePin,
  onToggleSelect,
}: {
  items: readonly UnifiedLibraryItem[];
  view: ViewMode;
  now: number;
  pinned: boolean;
  selectedIds: ReadonlySet<string>;
  anySelected: boolean;
  onOpen: (item: UnifiedLibraryItem) => void;
  onTogglePin: (id: string) => void;
  onToggleSelect: (id: string) => void;
}) {
  if (view === "list") {
    return (
      <ul className="m-0 list-none overflow-hidden rounded-paper bg-paper-2 p-0 shadow-line">
        {items.map((item) => (
          <LibraryRow
            key={item.id}
            item={item}
            now={now}
            pinned={pinned}
            selected={selectedIds.has(item.id)}
            anySelected={anySelected}
            onOpen={() => onOpen(item)}
            onTogglePin={() => onTogglePin(item.id)}
            onToggleSelect={item.kind === "piece" ? () => onToggleSelect(item.id) : undefined}
          />
        ))}
      </ul>
    );
  }
  return (
    <ul className={GRID}>
      {items.map((item) => (
        <LibraryCard
          key={item.id}
          item={item}
          now={now}
          pinned={pinned}
          selected={selectedIds.has(item.id)}
          anySelected={anySelected}
          onOpen={() => onOpen(item)}
          onTogglePin={() => onTogglePin(item.id)}
          onToggleSelect={item.kind === "piece" ? () => onToggleSelect(item.id) : undefined}
        />
      ))}
    </ul>
  );
}
