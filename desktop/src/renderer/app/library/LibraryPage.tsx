// The Library: the one shelf for everything Atlas made, walked along by day, each thing standing on
// it as itself, or as a list to search down. By kind, by work area, by name; what stays glides to
// its new place. The kind and the view are kept with the place, so coming back finds the shelf as
// it was.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useRef, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { useAllCodingJobs } from "../../api/coding-jobs";
import { useDocuments, useMarkRead } from "../../api/documents";
import { useEngine } from "../../api/engine-context";
import { useRepZone } from "../../api/settings";
import { allPublishedQuery, openFile, useFilesApi } from "../../api/published-files";
import { DayLeaf } from "../../components/face";
import { Icon } from "../../components/icon";
import { Empty, Page, ReadFailed, SectionLabel, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { useRovingList } from "../../components/use-roving-list";
import { Walk, WalkGroup } from "../../components/walk";
import { nextFrame } from "../../lib/timers";
import { useGlide } from "../../lib/use-glide";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { togglePinnedIds, usePinnedLibrary } from "../../store/sync-state";
import { downloadBatch, type DownloadableItem, downloadFile } from "../files/download";
import {
  openPiece,
  pinIdsOf,
  QuickLook,
  RATIOS,
  shapeOf,
  Shelf,
  ShelfRows,
  useLook,
  useMadeHere,
} from "../make";
import { areaLabel } from "../work";
import { useScreenMeta } from "../shell/screen-meta";
import { factsOf, LibraryCard, LibraryRow, LookKeys, wordOf } from "./LibraryCard";
import "./library.css";
import { ShelfBar, type ShelfView } from "./ShelfBar";
import {
  areasIn,
  buildUnifiedLibrary,
  filterUnifiedLibrary,
  groupIntoShelves,
  isLibraryTab,
  type LibraryShelf,
  LIBRARY_PAGE_SIZE,
  CREATE,
  sourceOf,
  UNIFIED_LIBRARY_TABS,
  type UnifiedLibraryItem,
  type UnifiedLibraryTab,
} from "./library-model";

/** The page's own column, for what stands over the lane. */
const GUTTER = "mx-(--walk-gutter)";

type Area = NonNullable<ArtifactView["area"]>;
/** The tab Make's nearly full line opens: everything, the largest first. */
const LARGEST = "largest";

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

/** Where the shelf stood as a thing on it was opened, kept with the place for coming back to it. */
function standingAt(kept: string | undefined): { x: number; y: number; count: number } | null {
  const [x, y, count] = (kept ?? "").split(" ").map(Number);
  return x !== undefined && y !== undefined && count ? { x, y, count } : null;
}

const scrollerIn = (shelf: HTMLElement | null) =>
  shelf?.querySelector<HTMLElement>("[data-walk-lane], [data-library-list]") ?? null;

export function LibraryPage() {
  const engine = useEngine();
  const navigator = useNavigator();
  const filesApi = useFilesApi();
  const now = useNow(60_000);
  const zone = useRepZone();
  useScreenMeta({ crumbs: [["Library"]] });

  const publishedRead = useQuery(allPublishedQuery(engine));
  const documentsRead = useDocuments();
  const markRead = useMarkRead().mutate;
  const jobs = useAllCodingJobs() ?? [];

  const nav = useStore(navigator.$nav);
  const named = nav.view?.kind ?? nav.tab;
  const tab: UnifiedLibraryTab = isLibraryTab(named) ? named : "all";
  const view: ShelfView = nav.view?.show === "list" ? "list" : "grid";
  const [query, setQuery] = useState("");
  const [area, setArea] = useState<Area | null>(null);
  const [largest, setLargest] = useState(nav.tab === LARGEST);
  const [visibleCount, setVisibleCount] = useState(
    () => standingAt(nav.view?.stood)?.count ?? LIBRARY_PAGE_SIZE,
  );
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<string>>(new Set());
  const [downloading, setDownloading] = useState(false);

  const pinnedIds = usePinnedLibrary();
  const pinnedSet = new Set(pinnedIds);
  const idsOf = (item: UnifiedLibraryItem) =>
    item.kind === "piece" ? pinIdsOf(item.piece) : [item.id];
  const isPinned = (item: UnifiedLibraryItem) => idsOf(item).some((id) => pinnedSet.has(id));

  const files = publishedRead.data?.files ?? [];
  const docs = documentsRead.data?.documents ?? [];
  const askedFor = new Map(
    useMadeHere().flatMap((made) => (made.session ? [[made.session, made.words] as const] : [])),
  );
  const allItems = buildUnifiedLibrary({ files, docs, jobs, askedFor });
  const areas = areasIn(allItems);
  const shownArea = area && areas.includes(area) ? area : null;
  const filtered = filterUnifiedLibrary(allItems, tab, query).filter(
    (item) => !shownArea || (item.kind === "piece" && item.area === shownArea),
  );

  const sizeOf = (item: UnifiedLibraryItem) => (item.kind === "piece" ? item.size : 0);
  const pinnedItems = largest ? [] : filtered.filter(isPinned);
  const unpinnedItems = largest
    ? [...filtered].sort((a, b) => sizeOf(b) - sizeOf(a))
    : filtered.filter((item) => !isPinned(item));
  const shownUnpinned = unpinnedItems.slice(0, visibleCount);
  const remaining = Math.max(0, unpinnedItems.length - shownUnpinned.length);
  const shelves = largest
    ? [{ key: LARGEST, label: "Largest first", leaf: null, items: shownUnpinned }]
    : groupIntoShelves(shownUnpinned, now, zone);
  const visibleItems = [...pinnedItems, ...shownUnpinned];
  const stretches: readonly LibraryShelf[] = [
    ...(pinnedItems.length > 0
      ? [{ key: "pinned", label: "Pinned", leaf: null, items: pinnedItems }]
      : []),
    ...shelves,
  ];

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

  // What stays on the shelf goes to its new place, and what comes to it fades in.
  const shelf = useRef<HTMLElement>(null);
  const noteWhere = useGlide(shelf, "data-look");
  const look = useLook();
  const stood = useRef(false);
  const standAsLeft = (el: HTMLDivElement | null) => {
    const undo = listRef(el);
    const was = standingAt(nav.view?.stood);
    // Once, and a frame on, when what stands there has its size.
    if (el && was && !stood.current)
      nextFrame(() => {
        const at = scrollerIn(shelf.current);
        if (!at) return;
        at.scrollLeft = was.x;
        at.scrollTop = was.y;
      });
    if (el) stood.current = true;
    return undo;
  };

  const loading = publishedRead.isPending && documentsRead.isPending && allItems.length === 0;
  const bothFailed = publishedRead.isError && documentsRead.isError && allItems.length === 0;

  const tabs = UNIFIED_LIBRARY_TABS.map((spec) => ({
    ...spec,
    count:
      spec.key === "all"
        ? allItems.length
        : allItems.filter((item) => item.tab === spec.key).length,
    // A kind with nothing in it is no choice; the one being looked at stays.
  })).filter((spec) => spec.key === "all" || spec.key === tab || spec.count > 0);

  /** Back to the start of the lane, for a choice that changes what stands there. */
  const toStart = () => shelf.current?.querySelector("[data-walk-lane]")?.scrollTo?.({ left: 0 });

  const pickTab = (next: UnifiedLibraryTab) => {
    noteWhere();
    toStart();
    navigator.remember({ kind: next });
    setVisibleCount(LIBRARY_PAGE_SIZE);
    setSelectedIds(new Set());
  };

  const pickArea = (next: Area | null) => {
    noteWhere();
    toStart();
    setArea(next);
  };

  const changeQuery = (next: string) => {
    noteWhere();
    toStart();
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

  const togglePin = (item: UnifiedLibraryItem) => {
    noteWhere();
    // It stands somewhere else now; the keyboard goes with it.
    const held = document.activeElement?.closest("[data-look]")?.getAttribute("data-look");
    void togglePinnedIds(engine, idsOf(item));
    if (held === item.id)
      nextFrame(() =>
        shelf.current
          ?.querySelector<HTMLElement>(`[data-look="${CSS.escape(item.id)}"] [data-roving]`)
          ?.focus(),
      );
  };

  const loadOlder = () => setVisibleCount((count) => count + LIBRARY_PAGE_SIZE);

  const openItem = (item: UnifiedLibraryItem) => {
    const at = scrollerIn(shelf.current);
    if (at) {
      const { scrollLeft, scrollTop } = at;
      navigator.remember({
        stood: `${Math.round(scrollLeft)} ${Math.round(scrollTop)} ${visibleCount}`,
      });
    }
    if (item.kind === "brief") {
      navigator.go("documents", { id: item.doc.id });
      return;
    }
    if (item.kind === "piece") {
      if (item.unreadAs) markRead(item.unreadAs);
      openPiece(navigator, item.piece.id, "library");
      return;
    }
    if (item.kind === "app") {
      navigator.go("make", { tab: `site:${item.siteName}` });
      navigator.remember({ under: "library" });
      return;
    }
    openExternalUrl(item.url);
  };

  const drawn = (item: UnifiedLibraryItem) => ({
    item,
    now,
    zone,
    pinned: isPinned(item),
    selected: selectedIds.has(item.id),
    anySelected,
    onOpen: () => openItem(item),
    onTogglePin: () => togglePin(item),
    onToggleSelect: item.kind === "piece" ? () => toggleSelect(item.id) : undefined,
  });

  return (
    <Page
      title="Library"
      measure="walk"
      right={
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button type="button" variant="quiet" size="sm">
              <Icon name="plus" size="xs" />
              New
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" aria-label="New">
            {CREATE.map((one) => (
              <DropdownMenuItem
                key={one.kind}
                onSelect={() => {
                  navigator.go("make", { tab: `kind:${one.kind}` });
                  navigator.remember({ under: "library" });
                }}
              >
                <Icon name={one.icon} size="s" />
                {one.label}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      }
    >
      <section ref={shelf} aria-label="Library" data-library-view={view} className="contents">
        <ShelfBar
          tabs={tabs}
          tab={tab}
          onTab={pickTab}
          tabsLabel="Library categories"
          view={view}
          onView={(next) => navigator.remember({ show: next })}
          find={query}
          onFind={changeQuery}
          findLabel="Find in library"
          clearLabel="Clear library search"
          className={GUTTER}
        >
          {areas.length > 0 && <AreaKey areas={areas} area={shownArea} onArea={pickArea} />}
          {downloadableVisible.length > 0 && (
            <div className="flex items-center gap-1" data-library-bulk-bar="">
              {anySelected && selectedDownloadable.length < downloadableVisible.length && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label="Select visible"
                  onClick={() => setSelectedIds(new Set(downloadableVisible.map((i) => i.id)))}
                >
                  Select all
                </Button>
              )}
              {anySelected && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label="Clear selection"
                  onClick={() => setSelectedIds(new Set())}
                >
                  Clear
                </Button>
              )}
              <DownloadKey
                selected={anySelected ? selectedDownloadable.length : null}
                all={downloadableVisible.length}
                busy={downloading}
                onDownload={() => void runBatchDownload()}
              />
            </div>
          )}
        </ShelfBar>
        {publishedRead.data?.warning && (
          <p className={cn("m-0 flex flex-wrap items-center gap-2 text-body text-ink", GUTTER)}>
            Atlas&apos;s file space is nearly full.
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-pressed={largest}
              onClick={() => setLargest(!largest)}
            >
              Largest first
            </Button>
          </p>
        )}

        {bothFailed ? (
          <div className={GUTTER}>
            <ReadFailed
              what="your library"
              busy={publishedRead.isFetching || documentsRead.isFetching}
              onRetry={() => {
                void publishedRead.refetch();
                void documentsRead.refetch();
              }}
            />
          </div>
        ) : loading ? (
          <div className={GUTTER}>
            <Skeleton rows={3} columns={3} />
          </div>
        ) : visibleItems.length === 0 ? (
          <div className={GUTTER}>
            <Empty
              icon="layers"
              title={
                query.trim()
                  ? `Nothing in your library matches "${query.trim()}".`
                  : tab !== "all"
                    ? "Nothing in this category yet."
                    : "Nothing in your library yet."
              }
            />
          </div>
        ) : (
          <div ref={standAsLeft} onKeyDown={onKeyDown} onFocus={onFocus} className="contents">
            {view === "grid" ? (
              <Walk label="What Atlas made" className="min-h-[220px]">
                <ShelfLane
                  stretches={stretches}
                  piece={(item) => (
                    <LibraryCard
                      key={item.id}
                      {...drawn(item)}
                      lifted={look.at === item.id}
                      onLook={() => look.open(item.id)}
                    />
                  )}
                />
                {remaining > 0 && <Older onLane left={remaining} onLoad={loadOlder} />}
              </Walk>
            ) : (
              // The list goes down under a page that stays, so its kinds and Find stay in reach.
              <div className="library-list relative -mt-3 flex min-h-0 flex-1 flex-col">
                <div
                  data-library-list=""
                  className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-(--walk-gutter) pt-3 pb-10"
                >
                  <div className="flex flex-col gap-6">
                    {stretches.map((stretch) => (
                      <section
                        key={stretch.key}
                        className="flex flex-col gap-2"
                        aria-label={stretch.label}
                      >
                        <div className="flex h-8 items-center gap-2">
                          {stretch.leaf && <DayLeaf {...stretch.leaf} />}
                          <SectionLabel as="h2">{stretch.label}</SectionLabel>
                        </div>
                        <ul className="-mx-3 my-0 list-none p-0">
                          {stretch.items.map((item) => (
                            <LibraryRow
                              key={item.id}
                              {...drawn(item)}
                              underDay={stretch.leaf !== null}
                            />
                          ))}
                        </ul>
                      </section>
                    ))}
                    {remaining > 0 && (
                      <div className="flex justify-center pt-2">
                        <Older left={remaining} onLoad={loadOlder} />
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
        {look.at && (
          <QuickLook
            items={visibleItems.map((item) => ({
              id: item.id,
              title: item.title,
              icon: item.icon,
              word: wordOf(item),
              source: sourceOf(item),
              facts: factsOf(item, now, zone),
            }))}
            look={look}
            onOpen={(id) => {
              const item = visibleItems.find((one) => one.id === id);
              look.open(null);
              if (item) openItem(item);
            }}
            keysOf={(id) => {
              const item = visibleItems.find((one) => one.id === id);
              const face = item?.kind === "piece" ? item.piece.versions[0] : undefined;
              return (
                item && (
                  <LookKeys
                    item={item}
                    pinned={isPinned(item)}
                    onTogglePin={() => togglePin(item)}
                    onDownload={face && (() => void downloadFile(filesApi, openFile(face)))}
                  />
                )
              );
            }}
          />
        )}
      </section>
    </Page>
  );
}

/** Which work area's pieces to show. */
function AreaKey({
  areas,
  area,
  onArea,
}: {
  areas: readonly Area[];
  area: Area | null;
  onArea: (area: Area | null) => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="quiet" size="sm" aria-label="Filter by work area">
          {area ? areaLabel(area) : "All areas"}
          <Icon name="down" size="xs" className="text-ink-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" aria-label="Filter by work area">
        <DropdownMenuRadioGroup
          value={area ?? "all"}
          onValueChange={(value) => onArea(areas.find((one) => one === value) ?? null)}
        >
          <DropdownMenuRadioItem value="all">All areas</DropdownMenuRadioItem>
          {areas.map((one) => (
            <DropdownMenuRadioItem key={one} value={one}>
              {areaLabel(one)}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Everything shown, as a small key; once something is chosen, that, as the page's main key. */
function DownloadKey({
  selected,
  all,
  busy,
  onDownload,
}: {
  selected: number | null;
  all: number;
  busy: boolean;
  onDownload: () => void;
}) {
  if (selected === null) {
    const name = `Download all · ${all}`;
    return (
      <Button
        type="button"
        variant="quiet"
        size="sm"
        aria-label={name}
        disabled={busy}
        onClick={onDownload}
      >
        <Icon name="download" size="xs" />
        Download {all}
      </Button>
    );
  }
  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      aria-label={`Download selected · ${selected}`}
      disabled={busy}
      onClick={onDownload}
    >
      <Icon name="download" size="xs" />
      {selected}
    </Button>
  );
}

/** The days along the lane, each with its pieces. */
function ShelfLane({
  stretches,
  piece,
}: {
  stretches: readonly LibraryShelf[];
  piece: (item: UnifiedLibraryItem) => ReactNode;
}) {
  return (
    <Shelf>
      {(rows) =>
        stretches.map(({ key, label, leaf, items }) => (
          <WalkGroup
            key={key}
            name={label}
            lead={leaf && <DayLeaf {...leaf} />}
            className="shelf-rows"
          >
            <ShelfRows
              items={items}
              rows={rows}
              ratioOf={(item) => RATIOS[shapeOf(sourceOf(item))]}
            >
              {piece}
            </ShelfRows>
          </WalkGroup>
        ))
      }
    </Shelf>
  );
}

/** What is older, brought in as the user comes near it, or by its key. */
function Older({
  left,
  onLoad,
  onLane = false,
}: {
  left: number;
  onLoad: () => void;
  /** The arrows bring it near, which loads it: a Tab stop would go as it was reached. */
  onLane?: boolean;
}) {
  const watch = (key: HTMLButtonElement | null) => {
    const lane = key?.closest("[data-walk-lane]");
    if (!key || !lane || typeof IntersectionObserver === "undefined") return;
    const near = new IntersectionObserver(([entry]) => entry?.isIntersecting && onLoad(), {
      root: lane,
      rootMargin: "0px 800px",
    });
    near.observe(key);
    return () => near.disconnect();
  };
  return (
    <Button
      ref={watch}
      tabIndex={onLane ? -1 : undefined}
      type="button"
      variant="quiet"
      size="sm"
      className="flex-none self-center"
      onClick={onLoad}
    >
      Load older · {left} more
    </Button>
  );
}
