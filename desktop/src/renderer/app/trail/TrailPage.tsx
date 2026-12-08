// What Atlas did: the statement behind Home's month line, newest first by day, with Find.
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
import { TrailEmpty, TrailList } from "./TrailList";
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
import { useMinute } from "../../lib/use-now";
import { FinancialLine } from "../approvals";

const SAY_MATCHES_MS = 400;
const FIND_MS = 300;

export function TrailPage() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const named = nav.view?.kind ?? nav.tab ?? undefined;
  const tab: TrailTab = isTrailTab(named) ? named : "all";
  const openFile = fileOnTrail(nav.id);
  useTrailCrumbs(openFile);
  const sources = useSources();
  const opened = useFile(openFile);
  const picture = opened.data?.kind === "image" ? opened.data : null;
  const fileBeside = openFile !== null && !opened.isPending && !picture ? openFile : null;
  const offline = useStore(useReach().$reach) === "offline";
  const [{ words: find, edit }, setSearch] = useState({ words: "", edit: 0 });
  const setFind = (words: string) =>
    setSearch((current) => (words === current.words ? current : { words, edit: current.edit + 1 }));
  const findRef = useRef<HTMLInputElement>(null);
  const { trail, records, said, words } = useTrailRead(find, offline);
  const lastPage = trail.data?.pageParams.at(-1);
  const previous = useTally();
  const financial = useFinancial();
  const basis = financial ? moneyBasis(financial) : null;
  const tally = financial ? financialTally(basis?.figures ?? [], previous?.answers ?? 0) : previous;
  const behind =
    financial && (tab === "grow" || tab === "save")
      ? basis
        ? benefitsBehind(financial, basis, tab)
        : []
      : null;
  const asked = !openFile && nav.id ? nav.id : null;
  const now = useMinute();
  const shown = records.filter((record) => inTab(record, tab, now) && matches(record, find));
  useSeenOnLeaving(shown);
  useWholeMonth(trail, tab !== "all", now);
  const links = useLinks();
  const { open, openRun, closeRun, closeFile, receipt, closeReceipt } = useOpening(tab, records);
  const receiptOf = receipt
    ? records.find((record) => record.id === receipt && hasReceipt(record))
    : undefined;
  const receiptRef = useRef<HTMLDivElement>(null);
  useAskedInView(receiptOf ? null : asked, records);
  useEffect(() => {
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
      measure="read"
      className="@container"
      line={
        trail.isError && !trail.data ? undefined : (
          <LineAsk text={said.line} spec={trailAsk(records.map((record) => record.text))} />
        )
      }
    >
      <TrailBar
        tab={tab}
        tally={tally}
        find={find}
        findRef={findRef}
        onFind={setFind}
        shown={shown}
        onOpen={open}
      />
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
              findRef={findRef}
              paging={{
                next: trail.hasNextPage ? (trail.data.pages.at(-1)?.next ?? null) : null,
                last: typeof lastPage === "string" ? lastPage : null,
                view: `${nav.visit}:${tab}:${words}`,
                edit,
                showingQuery: !trail.isPlaceholderData && find.trim() === words,
                state: trail.isFetchingNextPage
                  ? "reading"
                  : trail.isFetchNextPageError
                    ? "failed"
                    : "idle",
                load: async (cursor) => {
                  const result = await trail.fetchNextPage();
                  return result.data?.pageParams.at(-1) === cursor;
                },
              }}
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

function useTrailCrumbs(openFile: string | null) {
  const openFileName = useFile(openFile).data?.name;
  useScreenMeta({
    crumbs: openFile
      ? [["What Atlas did", ["trail"]], [openFileName ?? "File"]]
      : [["What Atlas did"]],
  });
}

function useTrailRead(find: string, offline: boolean) {
  const words = useSettled(find, FIND_MS).trim();
  const trail = useTrail(words);
  const pages = trail.data?.pages;
  const records = pages?.flatMap((page) => page.records) ?? [];
  const said = troubleSaid({
    first: pages?.[0],
    failed: trail.isError,
    refetchFailed: trail.isRefetchError,
    writing: records.filter((record) => record.live === "writing").length,
    offline,
  });
  return { trail, records, said, words };
}

function useAskedInView(asked: string | null, records: TrailRecord[]) {
  const shown = records.find((record) => record.id === asked);
  const row = shown ? rowId(shown) : null;
  useEffect(() => {
    if (row) document.getElementById(row)?.scrollIntoView({ block: "center" });
  }, [row]);
}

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

const hasReceipt = (record: TrailRecord) =>
  (!!record.out || !!record.worth || !!record.wentWithoutCard || !!record.doneForYou) &&
  record.link?.to !== "document" &&
  record.link?.to !== "file";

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

function TrailBar({
  tab,
  tally,
  find,
  findRef,
  onFind,
  shown,
  onOpen,
}: {
  tab: TrailTab;
  tally: Tally | null;
  find: string;
  findRef: React.RefObject<HTMLInputElement | null>;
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
      inputRef={findRef}
      anchor="find"
      className={tally ? "w-[240px] max-[640px]:w-full" : "w-[420px] max-w-full"}
    />
  );
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2.5 min-[641px]:flex-nowrap">
      {tally && (
        <div
          role="group"
          aria-label="This month's doors"
          className="flex min-h-9 min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1 text-meta text-ink-3 tabular-nums"
        >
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

function useWholeMonth(trail: ReturnType<typeof useTrail>, door: boolean, now: Date) {
  const pages = trail.data?.pages;
  const oldest = pages?.at(-1)?.records.at(-1)?.at;
  const month = new Date(now.getFullYear(), now.getMonth(), 1).getTime();
  const more =
    door && trail.hasNextPage && !trail.isFetching && !!oldest && Date.parse(oldest) >= month;
  const { fetchNextPage } = trail;
  useEffect(() => {
    if (more) void fetchNextPage();
  }, [more, fetchNextPage]);
}

function useSettled(value: string, ms: number): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => after(ms, () => setSettled(value)), [value, ms]);
  return settled;
}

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
      if (!ids.size) return;
      sources
        .markTrailRead([...ids])
        .then(() => queries.invalidateQueries({ queryKey: ["trail"] }))
        .catch(() => undefined);
    };
  }, [sources, queries]);
}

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

function Panel({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  return (
    <OpenLayer onClose={onClose}>
      <FocusScope
        asChild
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
