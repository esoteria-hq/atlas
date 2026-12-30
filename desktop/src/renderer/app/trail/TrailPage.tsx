// Activity: what Atlas did, wrote and set aside, as a walk back through the days, with tabs, Find
// and each thing's receipt beside it.
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import type { FinancialView } from "../../../contract/generated";
import { useDismissedCards } from "../../api/executions";
import { useTrailApi } from "../../api/engine-trail";
import { useFile } from "../../api/files";
import { benefitsBehind, financialTally, realizedBasis, useFinancial } from "../../api/financial";
import { useFilesApi } from "../../api/published-files";
import { type TrailEntry, useTrail } from "../../api/trail";
import { bookWords, hasMoney, type Tally, useTally } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { Page, ReadFailed, Skeleton, Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { Walk, WalkGroup } from "../../components/walk";
import { after } from "../../lib/timers";
import { useMinute } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { bookWord } from "../../lib/words";
import { FinancialLine } from "../approvals";
import { FileView } from "../files/FileView";
import { PictureViewer } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { fileOnTrail, trailIdOfFile, useLinks } from "../shell/links";
import { useScreenMeta } from "../shell/screen-meta";
import { DismissedCards } from "./DismissedCards";
import { ShowEarlier, TrailEmpty, TrailList } from "./TrailList";
import { MonthSaid } from "./MonthSaid";
import { makeRoom, TrailBeside } from "./TrailBeside";
import { TrailReceipt } from "./TrailReceipt";
import { TrailRun } from "./TrailRun";
import { rowId } from "./trail-rows";
import {
  EMPTY_SAYS,
  inTab,
  isAction,
  isSayTab,
  isTrailTab,
  isWritten,
  matches,
  monthParts,
  TRAIL_TABS,
  type TrailTab,
  troubleSaid,
} from "./trail-words";

const SAY_MATCHES_MS = 400;
const FIND_MS = 300;

export function TrailPage() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const named = nav.view?.kind ?? nav.tab ?? undefined;
  const tab: TrailTab = isTrailTab(named) ? named : "all";
  const openFile = fileOnTrail(nav.id);
  useTrailCrumbs(openFile);
  const files = useFilesApi();
  const opened = useFile(openFile);
  const picture = opened.data?.kind === "image" ? opened.data : null;
  const fileBeside = openFile !== null && !opened.isPending && !picture ? openFile : null;
  const isFile = (record: TrailEntry) =>
    record.display?.link?.to === "file" && record.display.link.id === openFile;
  const offline = useStore(useReach().$reach) === "offline";
  const [find, setFind] = useState("");
  const { trail, records, said } = useTrailRead(find, offline);
  const month = trail.data?.pages[0]?.month ?? [];
  const dismissedCount = useDismissedCards().data?.cards.length ?? 0;
  const previous = useTally();
  const financial = useFinancial();
  const basis = financial ? realizedBasis(financial) : null;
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
  const counts = {
    actions: records.filter(isAction).length,
    written: records.filter(isWritten).length,
    dismissed: dismissedCount,
  };
  useSeenOnLeaving(shown);
  useWholeMonth(trail, tab === "grow" || tab === "save" || tab === "answer" || isSayTab(tab), now);
  const links = useLinks();
  const { open, reach, openRun, closeRun, closeFile, receipt, closeReceipt } = useOpening(
    tab,
    records,
  );
  const receiptOf = records.find((record) => record.id === receipt && hasReceipt(record));
  const runOf = records.find((record) => record.id === openRun);
  const fileOf = records.find(isFile);
  useBesideInView(
    receiptOf ?? fileOf,
    records.find((record) => record.id === asked),
  );
  const regionLabel = `Activity: ${TRAIL_TABS.find((t) => t.key === tab)?.label ?? "All"}`;

  return (
    <Page
      title="Activity"
      measure="walk"
      about={
        trail.isError && !trail.data ? undefined : (
          <span className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <MonthSaid month={said.partly ? [] : month} said={said.line} />
            {tally && <StatDoors tab={tab} tally={tally} />}
          </span>
        )
      }
    >
      <TrailBar
        tab={tab}
        counts={counts}
        says={monthParts(month)}
        find={find}
        onFind={setFind}
        shown={shown}
        onOpen={open}
      />
      {said.partly && (
        <PartlyRead said={said.partly} offline={offline} onTryAgain={() => void trail.refetch()} />
      )}
      {tab === "dismissed" ? (
        <DismissedCards label={regionLabel} find={find} />
      ) : behind && (tab === "grow" || tab === "save") ? (
        <Behind label={regionLabel} book={tab} benefits={behind} />
      ) : trail.data && shown.length > 0 ? (
        <TrailList
          label={regionLabel}
          records={shown}
          offline={offline}
          finding={find.trim() !== ""}
          isOpen={(record) =>
            record.id === asked || record.id === openRun || (openFile !== null && isFile(record))
          }
          canOpen={(record) => hasReceipt(record) || links.leads(record.display?.link)}
          onOpen={open}
          onReach={reach}
        >
          {trail.hasNextPage && <Earlier trail={trail} offline={offline} />}
        </TrailList>
      ) : (
        <div className="min-h-0 flex-1" role="region" aria-label={regionLabel}>
          {trail.data ? (
            <Nothing
              tab={tab}
              finding={find.trim() !== ""}
              onShowEverything={() => {
                navigator.remember({ kind: "all" });
                setFind("");
              }}
            >
              {trail.hasNextPage && <Earlier trail={trail} offline={offline} />}
            </Nothing>
          ) : (
            <NotRead
              failed={trail.isError}
              cantRead={said.cantRead}
              offline={offline}
              onTryAgain={() => void trail.refetch()}
            />
          )}
        </div>
      )}
      {fileBeside && (
        <TrailBeside
          row={fileOf ? rowId(fileOf) : ""}
          label={opened.data?.name ?? "File"}
          wide
          onClose={closeFile}
        >
          <div data-file-beside="">
            <FileView id={fileBeside} onClose={closeFile} />
          </div>
        </TrailBeside>
      )}
      {picture && (
        <PictureViewer pictures={[viewedPicture(files, picture)]} at={0} onClose={closeFile} />
      )}
      {!openFile && receiptOf && (
        <TrailBeside row={rowId(receiptOf)} label={receiptOf.text} onClose={closeReceipt}>
          <TrailReceipt key={receiptOf.id} record={receiptOf} onClose={closeReceipt} />
        </TrailBeside>
      )}
      {!openFile && !receiptOf && runOf && (
        <TrailBeside row={rowId(runOf)} label="Inbox read result" onClose={closeRun}>
          <TrailRun record={runOf} onClose={closeRun} />
        </TrailBeside>
      )}
    </Page>
  );
}

function useTrailCrumbs(openFile: string | null) {
  const openFileName = useFile(openFile).data?.name;
  useScreenMeta({
    crumbs: openFile ? [["Activity", ["trail"]], [openFileName ?? "File"]] : [["Activity"]],
  });
}

function useTrailRead(find: string, offline: boolean) {
  const trail = useTrail(useSettled(find, FIND_MS));
  const pages = trail.data?.pages;
  const records = pages?.flatMap((page) => page.records) ?? [];
  const said = troubleSaid({
    first: pages?.[0],
    failed: trail.isError,
    refetchFailed: trail.isRefetchError,
    writing: records.filter((record) => record.display?.live === "writing").length,
    offline,
  });
  return { trail, records, said };
}

/** The row something stands beside, or the one a link named, in view with room for it. */
function useBesideInView(opened: TrailEntry | undefined, asked: TrailEntry | undefined) {
  const shown = opened ?? asked;
  const row = shown ? rowId(shown) : null;
  const wide = opened?.display?.link?.to === "file";
  useEffect(() => {
    if (row) makeRoom(row, wide);
  }, [row, wide]);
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
    <>
      {!failed ? (
        <Skeleton rows={4} height={54} />
      ) : offline ? (
        <p role="alert" className="m-0 w-full py-6 text-center text-body text-ink-2">
          {cantRead}.
        </p>
      ) : (
        <ReadFailed what="what it did" onRetry={onTryAgain} />
      )}
    </>
  );
}

const hasReceipt = (record: TrailEntry) =>
  (!!record.flags?.out ||
    !!record.value?.worth ||
    !!record.flags?.wentWithoutCard ||
    !!record.flags?.doneForYou) &&
  record.display?.link?.to !== "document" &&
  record.display?.link?.to !== "file";

function useOpening(tab: TrailTab, records: readonly TrailEntry[]) {
  const navigator = useNavigator();
  const links = useLinks();
  const [openRun, setOpenRun] = useState<string | null>(null);
  const receipt = useStore(navigator.$nav).id;
  const openedFrom = useRef<TrailEntry | null>(null);
  const backToRow = () => {
    const row = openedFrom.current ?? records.find((record) => record.id === receipt);
    if (row) document.getElementById(rowId(row))?.focus();
  };
  const open = (record: TrailEntry) => {
    if (record.attribution?.inboxRun) {
      openedFrom.current = record;
      if (receipt) navigator.go("trail", { tab });
      setOpenRun(openRun === record.id ? null : record.id);
    } else if (hasReceipt(record)) {
      openedFrom.current = record;
      setOpenRun(null);
      navigator.go("trail", receipt === record.id ? { tab } : { id: record.id, tab });
    } else if (record.display?.link?.to === "file") {
      openedFrom.current = record;
      navigator.go("trail", { id: trailIdOfFile(record.display.link.id), tab });
    } else if (record.display?.link) links.follow(record.display.link);
  };
  /** With something open beside a row, the arrows carry it on to the next that opens here. */
  const reach = (record: TrailEntry) => {
    const file = record.display?.link?.to === "file" ? record.display.link.id : null;
    const to = hasReceipt(record) ? record.id : file && trailIdOfFile(file);
    if (!receipt || !to || to === receipt) return;
    openedFrom.current = record;
    navigator.replace("trail", { id: to, tab });
  };
  const closeRun = () => {
    setOpenRun(null);
    backToRow();
  };
  const closeFile = () => {
    navigator.go("trail", { tab });
    backToRow();
  };
  const closeReceipt = () => {
    navigator.go("trail", { tab });
    backToRow();
  };
  return { open, reach, openRun, closeRun, closeFile, receipt, closeReceipt };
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

function StatDoors({ tab, tally }: { tab: TrailTab; tally: Tally }) {
  const navigator = useNavigator();
  const hasAny = hasMoney(tally, "grow") || hasMoney(tally, "save") || tally.answers > 0;
  if (!hasAny) return null;
  const pick = (kind: TrailTab) => navigator.remember({ kind: tab === kind ? "all" : kind });
  return (
    <div
      role="group"
      aria-label="This month's doors"
      className="flex flex-wrap items-center gap-2 text-meta"
    >
      {(["grow", "save"] as const).map(
        (book) =>
          hasMoney(tally, book) && (
            <Door key={book} on={tab === book} onPress={() => pick(book)}>
              <BookMark book={book} />{" "}
              <b className="font-bold text-ink">{bookWords(tally, book)}</b> {bookWord(book, true)}
            </Door>
          ),
      )}
      {tally.answers > 0 && (
        <Door on={tab === "answer"} onPress={() => pick("answer")}>
          <b className="font-medium text-ink">{tally.answers}</b>{" "}
          {tally.answers === 1 ? "answer" : "answers"}
        </Door>
      )}
    </div>
  );
}

function TrailBar({
  tab,
  counts,
  says,
  find,
  onFind,
  shown,
  onOpen,
}: {
  tab: TrailTab;
  counts: { actions: number; written: number; dismissed: number };
  /** This month's actions by whose say-so each went on: a filter each. */
  says: readonly { key: TrailTab; count: number }[];
  find: string;
  onFind: (find: string) => void;
  shown: readonly TrailEntry[];
  onOpen: (record: TrailEntry) => void;
}) {
  const navigator = useNavigator();
  const matchesSaid = useMatchesSaid(find, shown.length);
  const openTheOne = (event: FormEvent) => {
    event.preventDefault();
    if (!find.trim()) return;
    const [only, ...more] = shown;
    if (only && more.length === 0) onOpen(only);
  };
  const filters: readonly { key: TrailTab; count: number }[] = [
    { key: "all", count: 0 },
    { key: "actions", count: counts.actions },
    ...says,
    { key: "written", count: counts.written },
    { key: "dismissed", count: counts.dismissed },
  ];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2.5">
      <div className="flex min-w-0 flex-[1_1_360px]">
        <Tabs
          tabs={filters.map(({ key, count }) => ({
            key,
            label: TRAIL_TABS.find((one) => one.key === key)?.label ?? key,
            ...(count > 0 ? { count } : {}),
          }))}
          current={tab}
          onPick={(kind) => navigator.remember({ kind })}
          label="Activity sections"
          fold={false}
        />
      </div>
      <SearchField
        value={find}
        onValue={onFind}
        onSubmit={openTheOne}
        placeholder="Find"
        label="Find in Activity"
        anchor="find"
        className="h-9 w-[200px] flex-none max-[900px]:w-[150px]"
      />
      <p role="status" aria-live="polite" className="sr-only">
        {matchesSaid}
      </p>
    </div>
  );
}

function Behind({
  label,
  book,
  benefits,
}: {
  label: string;
  book: "grow" | "save";
  benefits: FinancialView[];
}) {
  const word = bookWord(book, true);
  if (benefits.length === 0)
    return (
      <section aria-label={`What was ${word}`}>
        <TrailEmpty title={`Nothing ${word} yet`} />
      </section>
    );
  return (
    <Walk label={label} flat>
      <WalkGroup name={`What was ${word}`}>
        {benefits.map((benefit) => (
          <div
            key={benefit.outcome_id ?? ""}
            data-walk-item=""
            className="max-h-full w-[380px] flex-none self-start overflow-auto rounded-[10px]"
          >
            <FinancialLine value={benefit} done />
          </div>
        ))}
      </WalkGroup>
    </Walk>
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
        "inline-flex h-[30px] max-w-full items-center gap-1.5 rounded-[10px] px-3 text-left text-ink-2 transition-colors hover:bg-paper",
        on
          ? "bg-paper-3 text-ink shadow-[inset_0_0_0_1px_var(--color-ink)]"
          : "bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair)]",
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
  children,
}: {
  tab: TrailTab;
  finding: boolean;
  onShowEverything: () => void;
  children?: ReactNode;
}) {
  return (
    <TrailEmpty title={finding ? "Nothing matches" : EMPTY_SAYS[tab]}>
      {(finding || tab !== "all") && (
        <Button variant="ghost" onClick={onShowEverything}>
          Show everything
        </Button>
      )}
      {children}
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

function useSeenOnLeaving(shown: readonly TrailEntry[]) {
  const trail = useTrailApi();
  const queries = useQueryClient();
  const seen = useRef(new Set<string>());
  useEffect(() => {
    for (const record of shown) if (record.flags?.unseen) seen.current.add(record.id);
  });
  useEffect(() => {
    const ids = seen.current;
    return () => {
      if (!ids.size) return;
      trail
        .markTrailRead([...ids])
        .then(() => queries.invalidateQueries({ queryKey: ["trail"] }))
        .catch(() => undefined);
    };
  }, [trail, queries]);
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
