// Unified Library: one home for all Briefs, Canvases, Docs & decks, Apps, Media, Files & links.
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { Segmented } from "../../components/ui/segmented";
import { SearchField } from "../../components/ui/search-field";
import { useRovingList } from "../../components/use-roving-list";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { togglePinnedIds, usePinnedLibrary } from "../../store/sync-state";
import { downloadBatch, type DownloadableItem } from "../files/download";
import { GRID, openPiece, pinIdsOf } from "../make";
import { useScreenMeta } from "../shell/screen-meta";
import { LibraryCard, LibraryRow } from "./LibraryCard";
import {
  buildUnifiedLibrary,
  filterUnifiedLibrary,
  groupIntoShelves,
  LIBRARY_PAGE_SIZE,
  CREATE,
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
  const idsOf = (item: UnifiedLibraryItem) =>
    item.kind === "piece" ? pinIdsOf(item.piece) : [item.id];
  const isPinned = (item: UnifiedLibraryItem) => idsOf(item).some((id) => pinnedSet.has(id));

  const files = publishedRead.data?.files ?? [];
  const docs = documentsRead.data?.documents ?? [];
  const allItems = buildUnifiedLibrary({ files, docs, jobs });
  const filtered = filterUnifiedLibrary(allItems, tab, query);

  const pinnedItems = filtered.filter(isPinned);
  const unpinnedItems = filtered.filter((item) => !isPinned(item));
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

  const totalPinned = allItems.filter(isPinned).length;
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
      openPiece(navigator, item.piece.id, "library");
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
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button type="button" variant="primary" size="sm">
              <Icon name="plus" size="xs" />
              Create
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" aria-label="Create">
            {CREATE.map((one) => (
              <DropdownMenuItem
                key={one.kind}
                onSelect={() => navigator.go("make", { tab: `kind:${one.kind}` })}
              >
                <Icon name={one.icon} size="s" />
                {one.label}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      }
    >
      <section
        aria-label="Library"
        data-library-view=""
        className="flex min-h-0 flex-1 flex-col gap-5"
      >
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
                      ? `Download selected · ${selectedDownloadable.length}`
                      : `Download all · ${downloadableVisible.length}`}
                  </Button>
                </div>
              )}

              <Segmented
                label="Library view"
                value={view}
                size="sm"
                options={[
                  { value: "grid", name: "Grid", label: <Icon name="grid" size="xs" /> },
                  { value: "list", name: "List", label: <Icon name="list" size="xs" /> },
                ]}
                onChange={setView}
              />
            </div>
          </div>

          <Tabs
            tabs={tabs}
            current={tab}
            onPick={pickTab}
            label="Library categories"
            fold={false}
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
                  onTogglePin={(item) => void togglePinnedIds(engine, idsOf(item))}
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
                  onTogglePin={(item) => void togglePinnedIds(engine, idsOf(item))}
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
                  Load older · {remaining} more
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
  onTogglePin: (item: UnifiedLibraryItem) => void;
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
            onTogglePin={() => onTogglePin(item)}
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
          onTogglePin={() => onTogglePin(item)}
          onToggleSelect={item.kind === "piece" ? () => onToggleSelect(item.id) : undefined}
        />
      ))}
    </ul>
  );
}
