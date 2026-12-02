// What Atlas did (old Atlas apps/desktop/src/renderer/views/atlas/TrailScreen.tsx; old Atlas
// ADR-1991), redesigned in round 7 as the statement behind Home's month line (Akash: "show this
// information to the user in a better manner"). It answers a rep's three questions in order: what
// did Atlas do in my name (the Atlas line counts the week's and on whose say-so), what is it worth
// (the month's three doors, each a filter), and where is the thing it made (Find). Newest first by
// day; Find asks the engine for its words once the rep pauses, so it reaches the whole Trail, and
// Enter opens the one match; Show earlier reads further back. A row the rep hasn't seen is raised
// for the visit, and seen once they leave. A file opens beside the list, the list narrowing to a
// column; on a narrow window the file sits above it. A picture opens large over the page instead
// (PictureViewer.tsx). Under Everything, the cards the rep dismissed
// follow, each with Bring back (DismissedCards.tsx). Beside the heading, what Atlas is watching
// (Watching.tsx); the sidebar's What Atlas did and ⌥⌘I open this page (issue 76: one door). A
// money door shows only with money in it.
import { benefitsBehind, financialTally, moneyBasis, useFinancial } from "../../api/financial";
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useFile } from "../../api/files";
import { useSources } from "../../api/sources";
import type { FinancialView } from "../../../contract/generated";
import { type TrailRecord, useTrail } from "../../api/trail";
import { bookWords, hasMoney, type Tally, useTally } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { Page, ReadFailed, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { FileView } from "../files/FileView";
import { PictureViewer } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { LineAsk } from "../page-ask/LineAsk";
import { trailAsk } from "../page-ask/page-asks";
import { fileOnTrail, trailIdOfFile, useLinks } from "../shell/links";
import { useScreenMeta } from "../shell/screen-meta";
import { ShowEarlier, TrailEmpty, TrailList } from "./TrailList";
import { rowId } from "./trail-rows";
import { DismissedCards } from "./DismissedCards";
import { TrailReceipt } from "./TrailReceipt";
import { FocusScope } from "@radix-ui/react-focus-scope";
import { OpenLayer } from "../../components/open-layer";
import { bringIntoView } from "../../lib/scroll-into-view";
import {
  EMPTY_SAYS,
  inTab,
  isTrailTab,
  matches,
  TRAIL_TABS,
  type TrailTab,
  troubleSaid,
} from "./trail-words";
import { after } from "../../lib/timers";
import { FinancialLine } from "../approvals";

/** How long Find waits after typing before it says how many records match. */
const SAY_MATCHES_MS = 400;
/** How long Find waits after typing before it asks the engine for its words. */
const FIND_MS = 300;

export function TrailPage() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  // The tab picked here, else the one a navigation named (opening or closing a file keeps it).
  const named = nav.view?.kind ?? nav.tab ?? undefined;
  const tab: TrailTab = isTrailTab(named) ? named : "all";
  const openFile = fileOnTrail(nav.id);
  useTrailCrumbs(openFile);
  const sources = useSources();
  const opened = useFile(openFile);
  // A picture opens large over the page; any other file beside the list, once Atlas knows which.
  const picture = opened.data?.kind === "image" ? opened.data : null;
  const fileBeside = openFile !== null && !opened.isPending && !picture ? openFile : null;
  const offline = useStore(useReach().$reach) === "offline";
  const [find, setFind] = useState("");
  const { trail, records, said } = useTrailRead(find, offline);
  const previous = useTally();
  const financial = useFinancial();
  // The doors say what Home's line says: realized this month once anything was, else in play.
  const basis = financial ? moneyBasis(financial) : null;
  const tally = financial ? financialTally(basis?.figures ?? [], previous?.answers ?? 0) : previous;
  // A Grow or Save door, pressed, lists the benefits that make up its figure, in place of rows.
  const behind =
    financial && (tab === "grow" || tab === "save")
      ? basis
        ? benefitsBehind(financial, basis, tab)
        : []
      : null;
  // A record asked for from elsewhere (the What Atlas did pane, a Result's Open the record on
  // Home) is shown lit and brought into view.
  const asked = !openFile && nav.id ? nav.id : null;
  const shown = records.filter((record) => inTab(record, tab) && matches(record, find));
  useSeenOnLeaving(shown);
  useWholeMonth(trail, tab !== "all");
  const links = useLinks();
  const { open, openRun, closeRun, closeFile, receipt, closeReceipt } = useOpening(tab, records);
  const receiptOf = receipt
    ? records.find((record) => record.id === receipt && hasReceipt(record))
    : undefined;
  const receiptRef = useRef<HTMLDivElement>(null);
  useAskedInView(receiptOf ? null : asked, records);
  useEffect(() => {
    // R121 (d): the opened receipt is brought into view, smoothly, by the shared least move; on a
    // narrow window it stands above the list in the row's place, so the panel takes its place.
    if (receiptRef.current) bringIntoView(receiptRef.current, { smooth: true });
  }, [receiptOf?.id]);
  useEffect(() => {
    const panel = document.querySelector<HTMLElement>("main [data-file-beside]");
    if (panel) bringIntoView(panel, { smooth: true });
  }, [fileBeside]);
  const beside = fileBeside !== null || receiptOf !== undefined;

  return (
    <Page
      title="What Atlas did"
      icon="layers"
      measure="read"
      className="@container"
      // A read that failed with nothing to show says so once, in the body (R29): no line above.
      line={
        trail.isError && !trail.data ? undefined : (
          <LineAsk text={said.line} spec={trailAsk(records.map((record) => record.text))} />
        )
      }
    >
      <TrailBar tab={tab} tally={tally} find={find} onFind={setFind} shown={shown} onOpen={open} />
      {behind && (tab === "grow" || tab === "save") && <Behind book={tab} benefits={behind} />}
      {said.partly && (
        <PartlyRead said={said.partly} offline={offline} onTryAgain={() => void trail.refetch()} />
      )}
      <div
        className={cn(
          "grid items-start gap-[18px]",
          fileBeside && "@min-[700px]:grid-cols-[minmax(220px,280px)_minmax(0,1fr)]",
          !openFile &&
            receiptOf &&
            "@min-[700px]:grid-cols-[minmax(220px,1fr)_minmax(320px,420px)]",
        )}
      >
        <div
          className="min-w-0"
          role="region"
          aria-label={`What Atlas did: ${TRAIL_TABS.find((t) => t.key === tab)?.label}`}
        >
          {behind ? null : trail.data ? (
            <TrailList
              records={shown}
              // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
              now={new Date()}
              offline={offline}
              openRun={openRun}
              narrow={beside}
              finding={find.trim() !== ""}
              isOpen={(record) =>
                record.id === asked ||
                record.id === receipt ||
                (record.link?.to === "file" && record.link.id === openFile)
              }
              canOpen={(record) => hasReceipt(record) || links.leads(record.link)}
              onOpen={open}
              onCloseRun={closeRun}
              inView={asked}
            >
              {shown.length === 0 && (
                <Nothing
                  tab={tab}
                  finding={find.trim() !== ""}
                  onShowEverything={() => {
                    navigator.remember({ kind: "all" });
                    setFind("");
                  }}
                />
              )}
              {trail.hasNextPage && <Earlier trail={trail} offline={offline} />}
            </TrailList>
          ) : (
            <NotRead
              failed={trail.isError}
              cantRead={said.cantRead}
              offline={offline}
              onTryAgain={() => void trail.refetch()}
            />
          )}
        </div>
        {fileBeside && <Beside id={fileBeside} onClose={closeFile} />}
        {picture && (
          <PictureViewer pictures={[viewedPicture(sources, picture)]} at={0} onClose={closeFile} />
        )}
        {!openFile && receiptOf && (
          <div
            ref={receiptRef}
            className="order-first @min-[700px]:sticky @min-[700px]:top-3 @min-[700px]:order-none @min-[700px]:max-h-[calc(100dvh-80px)] @min-[700px]:overflow-auto"
          >
            <Panel key={receiptOf.id} onClose={closeReceipt}>
              <TrailReceipt record={receiptOf} onClose={closeReceipt} />
            </Panel>
          </div>
        )}
      </div>
      {tab === "all" && !find.trim() && <DismissedCards />}
    </Page>
  );
}

/** The bar's crumbs: What Atlas did, and the file open on it. */
function useTrailCrumbs(openFile: string | null) {
  const openFileName = useFile(openFile).data?.name;
  useScreenMeta({
    crumbs: openFile
      ? [["What Atlas did", ["trail"]], [openFileName ?? "File"]]
      : [["What Atlas did"]],
  });
}

/** The Trail as read for what Find has (settled), its records, and what the page says of them. */
function useTrailRead(find: string, offline: boolean) {
  const trail = useTrail(useSettled(find, FIND_MS));
  const pages = trail.data?.pages;
  const records = pages?.flatMap((page) => page.records) ?? [];
  const said = troubleSaid({
    first: pages?.[0],
    failed: trail.isError,
    refetchFailed: trail.isRefetchError,
    writing: records.filter((record) => record.live === "writing").length,
    offline,
    records,
  });
  return { trail, records, said };
}

/** A record asked for from elsewhere (the What Atlas did pane, a Result on Home), brought into view
 * once it shows. */
function useAskedInView(asked: string | null, records: TrailRecord[]) {
  const shown = records.find((record) => record.id === asked);
  const row = shown ? rowId(shown) : null;
  useEffect(() => {
    if (row) document.getElementById(row)?.scrollIntoView({ block: "center" });
  }, [row]);
}

/** The Trail before its first read: loading, or why it couldn't be read with Try again. */
function NotRead({
  failed,
  cantRead,
  offline,
  onTryAgain,
}: {
  failed: boolean;
  cantRead: string;
  offline: boolean;
  onTryAgain: () => void;
}) {
  return (
    <ol className="m-0 list-none p-0">
      {failed ? (
        <li>
          {offline ? (
            <p role="alert" className="m-0 text-body font-medium text-ink">
              {cantRead}.
            </p>
          ) : (
            <ReadFailed what="what it did" onRetry={onTryAgain} />
          )}
        </li>
      ) : (
        <li>
          <Skeleton rows={4} height={54} />
        </li>
      )}
    </ol>
  );
}

/** A record that reached someone, carries a door or was done for the user opens its receipt,
 * never nothing; one whose link is the thing itself (a document, a file) opens that instead. */
const hasReceipt = (record: TrailRecord) =>
  (!!record.out || !!record.worth || !!record.wentWithoutCard || !!record.doneForYou) &&
  record.link?.to !== "document" &&
  record.link?.to !== "file";

/** Opening a record: an inbox read's result in its row; what Atlas did in the rep's name, its
 * receipt beside the list; a file beside the list, on the same tab; focus going back to its row
 * when either closes; anything else where it leads. */
function useOpening(tab: TrailTab, records: readonly TrailRecord[]) {
  const navigator = useNavigator();
  const links = useLinks();
  const [openRun, setOpenRun] = useState<string | null>(null);
  const receipt = useStore(navigator.$nav).id;
  const openedFrom = useRef<TrailRecord | null>(null);
  const backToRow = () => {
    const row = openedFrom.current ?? records.find((record) => record.id === receipt);
    if (row) document.getElementById(rowId(row))?.focus();
  };
  const open = (record: TrailRecord) => {
    if (record.inboxRun) setOpenRun(openRun === record.id ? null : record.id);
    else if (hasReceipt(record)) {
      openedFrom.current = record;
      navigator.go("trail", { id: receipt === record.id ? undefined : record.id, tab });
    } else if (record.link?.to === "file") {
      openedFrom.current = record;
      navigator.go("trail", { id: trailIdOfFile(record.link.id), tab });
    } else if (record.link) links.follow(record.link);
  };
  const closeFile = () => {
    navigator.go("trail", { tab });
    backToRow();
  };
  const closeReceipt = () => {
    navigator.go("trail", { tab });
    backToRow();
  };
  return { open, openRun, closeRun: () => setOpenRun(null), closeFile, receipt, closeReceipt };
}

/** Over a list Atlas could only partly read: what is missing, and Try again. */
function PartlyRead({
  said,
  offline,
  onTryAgain,
}: {
  said: string;
  offline: boolean;
  onTryAgain: () => void;
}) {
  return (
    <div className="flex items-center gap-2.5 rounded-paper-2 px-3.5 py-3 text-body text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <Icon name="info" size="xs" />
      <span className="flex-1">{said}</span>
      {!offline && (
        <Button variant="quiet" size="sm" onClick={onTryAgain}>
          Try again
        </Button>
      )}
    </div>
  );
}

/** A file open beside the list: kept in view while the list scrolls; above it on a narrow window. */
function Beside({ id, onClose }: { id: string; onClose: () => void }) {
  return (
    <div
      data-file-beside=""
      className="max-[900px]:order-first min-[901px]:sticky min-[901px]:top-3 min-[901px]:max-h-[calc(100dvh-80px)] min-[901px]:overflow-auto"
    >
      <Panel key={id} onClose={onClose}>
        <FileView id={id} onClose={onClose} />
      </Panel>
    </div>
  );
}

/** The month's three doors, each a filter (pressed again, back to everything), and Find beside
 * them: Enter opens the one match. The doors show once the engine totals the month. */
function TrailBar({
  tab,
  tally,
  find,
  onFind,
  shown,
  onOpen,
}: {
  tab: TrailTab;
  tally: Tally | null;
  find: string;
  onFind: (find: string) => void;
  shown: readonly TrailRecord[];
  onOpen: (record: TrailRecord) => void;
}) {
  const navigator = useNavigator();
  const matchesSaid = useMatchesSaid(find, shown.length);
  const openTheOne = (event: FormEvent) => {
    event.preventDefault();
    if (!find.trim()) return;
    const [only, ...more] = shown;
    if (only && more.length === 0) onOpen(only);
  };
  const pick = (kind: TrailTab) => navigator.remember({ kind: tab === kind ? "all" : kind });
  const findBox = (
    <SearchField
      value={find}
      onValue={onFind}
      onSubmit={openTheOne}
      placeholder="Find"
      label="Find in What Atlas did"
      anchor="find"
      className={tally ? "w-[240px] max-[640px]:w-full" : "w-[420px] max-w-full"}
    />
  );
  // One line: the month's money as two figures, each the key to what makes it up, the answers as
  // a plain key, and Find at the right end (REDESIGN-R5 12). Pressed again, a figure shows
  // everything.
  return (
    // R90: when the money and Find do not fit one row, Find keeps its place at the right and the
    // money wraps under itself; one line of money sits on Find's middle as before.
    <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2.5 min-[641px]:flex-nowrap">
      {tally && (
        <div
          role="group"
          aria-label="This month's doors"
          className="flex min-h-9 min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1 text-meta text-ink-3 tabular-nums"
        >
          {/* A money door with nothing in it says nothing a user needs (issue 76). */}
          {(["grow", "save"] as const).map(
            (book) =>
              hasMoney(tally, book) && (
                <Door key={book} on={tab === book} onPress={() => pick(book)}>
                  <BookMark book={book} /> {book === "grow" ? "Grow" : "Save"}{" "}
                  <b className="font-medium text-ink">{bookWords(tally, book)}</b>
                </Door>
              ),
          )}
          {tally.answers > 0 && (
            <Door on={tab === "answer"} onPress={() => pick("answer")}>
              {tally.answers} {tally.answers === 1 ? "answer" : "answers"}
            </Door>
          )}
        </div>
      )}
      <div className={cn("ml-auto flex-none", tally && "max-[640px]:basis-full")}>{findBox}</div>
      <p role="status" aria-live="polite" className="sr-only">
        {matchesSaid}
      </p>
    </div>
  );
}

/** What makes up a pressed Grow or Save door: each benefit, as a card's figure reads, its amounts
 * adding up to the door's. */
function Behind({ book, benefits }: { book: "grow" | "save"; benefits: FinancialView[] }) {
  const word = book === "grow" ? "Grow" : "Save";
  return (
    <section aria-label={`What makes up ${word}`} className="flex flex-col gap-2">
      {benefits.length === 0 ? (
        <p className="m-0 px-1 text-faint text-ink-3">Nothing in {word} yet.</p>
      ) : (
        benefits.map((benefit) => <FinancialLine key={benefit.outcome_id ?? ""} value={benefit} />)
      )}
    </section>
  );
}

/** One door of the month: its mark, word and figure as text, pressed while the list shows only
 * it (its breakdown, for a money door). */
function Door({
  on,
  onPress,
  children,
}: {
  on: boolean;
  onPress: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      data-raw="chip"
      type="button"
      aria-pressed={on}
      onClick={onPress}
      className={cn(
        "inline-flex max-w-full flex-wrap items-center gap-x-1.5 rounded-[6px] px-1 py-0.5 text-left transition-colors hover:text-ink",
        on && "text-ink underline decoration-ink-3 underline-offset-[5px]",
      )}
    >
      {children}
    </button>
  );
}

/** Why a tab lists nothing, and the way back to everything. */
function Nothing({
  tab,
  finding,
  onShowEverything,
}: {
  tab: TrailTab;
  finding: boolean;
  onShowEverything: () => void;
}) {
  return (
    <TrailEmpty title={finding ? "Nothing matches" : EMPTY_SAYS[tab]}>
      {(finding || tab !== "all") && (
        <Button variant="ghost" onClick={onShowEverything}>
          Show everything
        </Button>
      )}
    </TrailEmpty>
  );
}

function Earlier({ trail, offline }: { trail: ReturnType<typeof useTrail>; offline: boolean }) {
  return (
    <ShowEarlier
      state={trail.isFetchingNextPage ? "reading" : trail.isFetchNextPageError ? "failed" : "idle"}
      offline={offline}
      onShow={() => void trail.fetchNextPage()}
    />
  );
}

/** While a door is pressed, reads back to the start of the month, so the door lists everything
 * its figure counts. */
function useWholeMonth(trail: ReturnType<typeof useTrail>, door: boolean) {
  const pages = trail.data?.pages;
  const oldest = pages?.at(-1)?.records.at(-1)?.at;
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date();
  const month = new Date(now.getFullYear(), now.getMonth(), 1).getTime();
  const more =
    door && trail.hasNextPage && !trail.isFetching && !!oldest && Date.parse(oldest) >= month;
  const { fetchNextPage } = trail;
  useEffect(() => {
    if (more) void fetchNextPage();
  }, [more, fetchNextPage]);
}

/** `value` once it has stayed the same for `ms`. */
function useSettled(value: string, ms: number): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => after(ms, () => setSettled(value)), [value, ms]);
  return settled;
}

/** Tells the engine, when the rep leaves the page, which unseen records it showed: they are raised
 * for the whole visit (however often the Trail is read again meanwhile) and plain on the next. */
function useSeenOnLeaving(shown: readonly TrailRecord[]) {
  const sources = useSources();
  const queries = useQueryClient();
  const seen = useRef(new Set<string>());
  useEffect(() => {
    for (const record of shown) if (record.unseen) seen.current.add(record.id);
  });
  useEffect(() => {
    const ids = seen.current;
    return () => {
      // One the engine didn't take is still unseen when the Trail is read next.
      if (!ids.size) return;
      sources
        .markTrailRead([...ids])
        .then(() => queries.invalidateQueries({ queryKey: ["trail"] }))
        .catch(() => undefined);
    };
  }, [sources, queries]);
}

/** What Find says once the rep pauses: how many records match. */
function useMatchesSaid(find: string, count: number): string {
  const [said, setSaid] = useState("");
  useEffect(() => {
    if (!find.trim()) return;
    return after(SAY_MATCHES_MS, () =>
      setSaid(count === 0 ? "Nothing matches" : `${count} ${count === 1 ? "record" : "records"}`),
    );
  }, [find, count]);
  return find.trim() ? said : "";
}

/** A receipt or a file beside the list: one layer Escape closes from anywhere (Rule B), and on
 * opening the keyboard moves into it, the next Tab its first key (Rule C.4; Radix's focus scope,
 * not trapped).
 * Closing puts focus back on its row (`useOpening`), never on whatever had it when it opened, so a
 * receipt swapped for another by a click leaves focus where the click put it. */
function Panel({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  return (
    <OpenLayer onClose={onClose}>
      <FocusScope
        asChild
        // Into the panel itself, so the next Tab is its first key (a receipt may have only one).
        onMountAutoFocus={(event) => {
          event.preventDefault();
          if (event.currentTarget instanceof HTMLElement)
            event.currentTarget.focus({ preventScroll: true });
        }}
        onUnmountAutoFocus={(event) => event.preventDefault()}
      >
        <div tabIndex={-1} className="outline-none focus-visible:outline-none">
          {children}
        </div>
      </FocusScope>
    </OpenLayer>
  );
}
