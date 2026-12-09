// Activity: the chronological log of what Atlas did, wrote and dismissed, with tabs and Find.
import { FocusScope } from "@radix-ui/react-focus-scope";
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import type { FinancialView } from "../../../contract/generated";
import { useDismissedCards } from "../../api/executions";
import { useFile } from "../../api/files";
import { benefitsBehind, financialTally, realizedBasis, useFinancial } from "../../api/financial";
import { useSources } from "../../api/sources";
import { type TrailEntry, useTrail } from "../../api/trail";
import { bookWords, hasMoney, type Tally, useTally } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { OpenLayer } from "../../components/open-layer";
import { Page, ReadFailed, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { bringIntoView } from "../../lib/scroll-into-view";
import { after } from "../../lib/timers";
import { useMinute } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { FinancialLine } from "../approvals";
import { FileView } from "../files/FileView";
import { PictureViewer } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { fileOnTrail, trailIdOfFile, useLinks } from "../shell/links";
import { useScreenMeta } from "../shell/screen-meta";
import { DismissedCards } from "./DismissedCards";
import { ShowEarlier, TrailEmpty, TrailList } from "./TrailList";
import { TrailReceipt } from "./TrailReceipt";
import { rowId } from "./trail-rows";
import {
  EMPTY_SAYS,
  inTab,
  isAction,
  isTrailTab,
  isWritten,
  matches,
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
  const sources = useSources();
  const opened = useFile(openFile);
  const picture = opened.data?.kind === "image" ? opened.data : null;
  const fileBeside = openFile !== null && !opened.isPending && !picture ? openFile : null;
  const offline = useStore(useReach().$reach) === "offline";
  const [find, setFind] = useState("");
  const { trail, records, said } = useTrailRead(find, offline);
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
  useWholeMonth(trail, tab === "grow" || tab === "save" || tab === "answer", now);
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
  const regionLabel = `Activity: ${TRAIL_TABS.find((t) => t.key === tab)?.label ?? "All"}`;

  return (
    <Page title="Activity" measure="read" className="@container">
      <div className="-mt-6 flex flex-wrap items-start justify-between gap-x-4 gap-y-3 max-[760px]:-mt-4">
        {!(trail.isError && !trail.data) && (
          <p className="m-0 max-w-[540px] text-lead text-ink-3">{said.line}</p>
        )}
        {tally && <StatDoors tab={tab} tally={tally} />}
      </div>
      <TrailBar
        tab={tab}
        counts={counts}
        find={find}
        onFind={setFind}
        shown={shown}
        onOpen={open}
      />
      {behind && (tab === "grow" || tab === "save") && <Behind book={tab} benefits={behind} />}
      {said.partly && (
        <PartlyRead said={said.partly} offline={offline} onTryAgain={() => void trail.refetch()} />
      )}
      {tab === "dismissed" ? (
        <div className="min-w-0" role="region" aria-label={regionLabel}>
          <DismissedCards find={find} />
        </div>
      ) : (
        <div
          className={cn(
            "grid items-start gap-[18px]",
            fileBeside && "@min-[700px]:grid-cols-[minmax(220px,280px)_minmax(0,1fr)]",
            !openFile &&
              receiptOf &&
              "@min-[700px]:grid-cols-[minmax(220px,1fr)_minmax(320px,420px)]",
          )}
        >
          <div className="min-w-0" role="region" aria-label={regionLabel}>
            {behind ? null : trail.data ? (
              <TrailList
                records={shown}
                offline={offline}
                openRun={openRun}
                narrow={beside}
                finding={find.trim() !== ""}
                showKindBadge={tab === "all"}
                isOpen={(record) =>
                  record.id === asked ||
                  record.id === receipt ||
                  (record.display?.link?.to === "file" && record.display.link.id === openFile)
                }
                canOpen={(record) => hasReceipt(record) || links.leads(record.display?.link)}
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
            <PictureViewer
              pictures={[viewedPicture(sources, picture)]}
              at={0}
              onClose={closeFile}
            />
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

function useAskedInView(asked: string | null, records: TrailEntry[]) {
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
    if (record.attribution?.inboxRun) setOpenRun(openRun === record.id ? null : record.id);
    else if (hasReceipt(record)) {
      openedFrom.current = record;
      navigator.go("trail", { id: receipt === record.id ? undefined : record.id, tab });
    } else if (record.display?.link?.to === "file") {
      openedFrom.current = record;
      navigator.go("trail", { id: trailIdOfFile(record.display.link.id), tab });
    } else if (record.display?.link) links.follow(record.display.link);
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

function StatDoors({ tab, tally }: { tab: TrailTab; tally: Tally }) {
  const navigator = useNavigator();
  const hasAny = hasMoney(tally, "grow") || hasMoney(tally, "save") || tally.answers > 0;
  if (!hasAny) return null;
  const pick = (kind: TrailTab) => navigator.remember({ kind: tab === kind ? "all" : kind });
  return (
    <div
      role="group"
      aria-label="This month's doors"
      className="flex flex-wrap items-center gap-2 text-meta tabular-nums"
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
          <b className="font-medium text-ink">{tally.answers}</b>{" "}
          {tally.answers === 1 ? "answer" : "answers"}
        </Door>
      )}
    </div>
  );
}

const SECTION_TABS: readonly { key: "all" | "actions" | "written" | "dismissed"; label: string }[] =
  [
    { key: "all", label: "All" },
    { key: "actions", label: "Actions" },
    { key: "written", label: "Written" },
    { key: "dismissed", label: "Dismissed" },
  ];

function TrailBar({
  tab,
  counts,
  find,
  onFind,
  shown,
  onOpen,
}: {
  tab: TrailTab;
  counts: { actions: number; written: number; dismissed: number };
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
  const countOf = (key: "all" | "actions" | "written" | "dismissed") =>
    key === "all" ? 0 : counts[key];
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-hair-2 pb-1">
      <div
        role="tablist"
        aria-label="Activity sections"
        className="flex flex-wrap items-center gap-1"
      >
        {SECTION_TABS.map((item) => {
          const active = tab === item.key;
          const count = countOf(item.key);
          return (
            <button
              key={item.key}
              data-raw="tab"
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => navigator.remember({ kind: item.key })}
              className={cn(
                "relative inline-flex items-center gap-1.5 px-2.5 pt-1.5 pb-2.5 text-body transition-colors",
                active
                  ? "font-medium text-ink after:absolute after:inset-x-2 after:-bottom-[5px] after:h-[2px] after:rounded-full after:bg-ink"
                  : "font-normal text-ink-3 hover:text-ink",
              )}
            >
              <span>{item.label}</span>
              {count > 0 && (
                <span className="rounded-full bg-paper-3 px-1.5 py-0.5 text-faint font-medium text-ink-2 tabular-nums">
                  {count}
                </span>
              )}
            </button>
          );
        })}
      </div>
      <div className="mb-1.5 ml-auto flex-none max-[640px]:basis-full">
        <SearchField
          value={find}
          onValue={onFind}
          onSubmit={openTheOne}
          placeholder="Find in Activity"
          label="Find in Activity"
          anchor="find"
          className="w-[240px] max-[640px]:w-full"
        />
      </div>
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
        "inline-flex h-8 max-w-full items-center gap-1.5 rounded-[10px] px-3 text-left text-ink-2 transition-colors hover:bg-paper",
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
  const sources = useSources();
  const queries = useQueryClient();
  const seen = useRef(new Set<string>());
  useEffect(() => {
    for (const record of shown) if (record.flags?.unseen) seen.current.add(record.id);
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
