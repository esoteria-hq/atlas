// An area's page: Make's page filled with the user's own work. Over both columns: the title, `Tune`
// at its right end once the area's brief is read (its card opens at the head of the work); the
// account (`WorkLine`, its words and money unchanged, without a cue); the box, the page's one
// invitation. Then two columns. The left is the work: `Needs you` (two rows at most), `Atlas
// noticed`, `Under way`, the board (the area's own shelves, app/work/board/) and `Done`. The right
// is what to do next: `Start something`, the page's one offer of its starts, seen on arrival; the
// area's day or its apps; its routines. Where both don't fit, the right column drops under the
// left, never a sideways scroll. A part with nothing is not drawn. `Needs you`, `Done` and any
// opened card are held to 760 px. `Needs you` and `Done` keep their row roving; one roving grid
// walks `Atlas noticed`, `Under way` and the board; the right column is one list the arrows walk.
// No dot light: a card lit here carries Work's own marker (components/lit-card.ts). Day one
// (nothing needed, noticed, on the board or done) arrives with focus in the box, and its
// right column, which holds only `Start something` then, takes a row of its own under the work,
// across the page, its starts a grid the arrows walk. States: first run, loading, a failed read of
// what needs the user, out of reach (the box and the start keys wait; every row stays readable).
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useConnectors } from "../../api/connectors";
import { useDocuments } from "../../api/documents";
import { useModelOff } from "../../api/health";
import { useNeeds } from "../../api/needs";
import { useRoutineSuggestions } from "../../api/routines";
import { useSkills } from "../../api/skills";
import { WithoutLight } from "../../components/lit-card";
import { Page, ReadFailed, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useRovingList } from "../../components/use-roving-list";
import { bringIntoView, wholeInView } from "../../lib/scroll-into-view";
import { nextFrame } from "../../lib/timers";
import { useGridColumns } from "../../lib/use-columns";
import { cn } from "../../lib/utils";
import { useSomethingLit } from "../../store/lit-card";
import { useNavigator } from "../../store/nav";
import { useKeysWait, useReachNow } from "../../store/reach";
import { ConnectMail, HomeMore, HomeSection, useConnectFirstRun } from "../home";
import { GRID } from "../make";
import { NeedsList } from "../needs/NeedsList";
import { useChatStores } from "../session";
import { $comingBackTo, focusFree, rowLeftDrawn } from "../shell/keep-place";
import { useScreenMeta } from "../shell/screen-meta";
import { TRAIL_ROWS, TrailRow } from "../trail";
import { type Area, type AreaId, areaById, type ListedStarter } from "./areas";
import { AreaBox, type BoxState, boxWith, EMPTY_BOX, useStartHere } from "./AreaBox";
import {
  AppsSide,
  AreaBoard,
  boardHolds as holdsOf,
  boardShelves,
  ListOpened,
  RoutinesSide,
  TodaySide,
  UnderWay,
  useBoardReads,
} from "./board";
import { SHELF } from "./board/board-words";
import { nextFor } from "./next-moves";
import { CARD_WIDTH, Noticed, TuneCard } from "./Noticed";
import { StartGallery } from "./StartGallery";
import { subjectOf } from "./starter-subject";
import { useAreaBrief } from "./area-brief";
import { MOST_NEEDS, useArea } from "./use-area";
import { useStartOrder } from "./use-start-order";
import { WorkLine } from "./WorkLine";
import { useSaid } from "../../components/say";
import { accountSentences, ALL_DONE, FIRST_RUN, allOf, SECTION, TUNE, workOf } from "./work-words";

/** The most acts `Done` shows. */
const MOST_DONE = 3;

export function WorkPage({ area: id }: { area: AreaId }) {
  const area = areaById(id);
  if (!area) return null;
  return (
    <WithoutLight value>
      <AreaPage area={area} />
    </WithoutLight>
  );
}

function AreaPage({ area }: { area: Area }) {
  const navigator = useNavigator();
  const queries = useQueryClient();
  const view = useArea(area.id);
  const needsRead = useNeeds();
  const connectors = useConnectors().data?.connectors ?? [];
  const documents = useDocuments().data?.documents ?? [];
  const skillsRead = useSkills();
  const suggestionsRead = useRoutineSuggestions();
  const brief = useAreaBrief(area.id);
  const offline = useReachNow() === "offline";
  const modelOff = useModelOff();
  const keysWait = useKeysWait();
  const lit = useSomethingLit();
  const {
    ref: needsRef,
    onKeyDown: needsKeys,
    onFocus: needsFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true });
  const {
    ref: gridRef,
    onKeyDown: gridKeys,
    onFocus: gridFocus,
  } = useRovingList<HTMLDivElement>({ columns: true });
  const { ref: doneRef, onKeyDown: doneKeys, onFocus: doneFocus } = useRovingList<HTMLDivElement>();
  const { ref: sideRef, onKeyDown: sideKeys, onFocus: sideFocus } = useRovingList<HTMLDivElement>();
  const {
    ref: wideRef,
    onKeyDown: wideKeys,
    onFocus: wideFocus,
  } = useRovingList<HTMLDivElement>({ columns: true });
  const measure = useRef<HTMLUListElement>(null);
  const columns = useGridColumns(measure);
  const field = useRef<HTMLTextAreaElement>(null);
  const [box, setBox] = useState<BoxState>(EMPTY_BOX);
  const [tuning, setTuning] = useState(false);
  const tuneKey = useRef<HTMLButtonElement>(null);
  const startHere = useStartHere(area);
  const chats = useStore(useChatStores().sessions.$sessions).sessions;
  const boardReads = useBoardReads({ area, view });
  const boardHolds = holdsOf(boardReads);
  // A list Atlas fills, opened from `Lists`, is the page's kept place, as Make's open piece is; one
  // the engine no longer lists leaves the page as it was.
  const listId = useStore(navigator.$nav).view?.list || null;
  const openList = listId ? (boardReads.prospectLists?.find((l) => l.id === listId) ?? null) : null;
  const closeList = () => {
    navigator.remember({ list: "" });
    nextFrame(() =>
      document
        .querySelector<HTMLElement>(`[data-tile-id="${CSS.escape(listId ?? "")}"]`)
        ?.focus({ preventScroll: true }),
    );
  };
  // The open list is no step of the history: the bar's Back closes it, as the × does.
  useScreenMeta(
    openList
      ? { crumbs: [[area.label], [openList.name]], back: closeList }
      : { crumbs: [[area.label]] },
  );
  // The end review, Finance 1: with the board's `Money` shelf drawn, the account carries no money;
  // the figures are said once, as tiles.
  const shelves = boardShelves(boardReads);
  const moneyOnBoard = shelves.money.length > 0;

  const acts = view.acts.slice(0, MOST_DONE);
  const moves = nextFor(area, suggestionsRead.data ?? [], view.starters);
  const openings = [moves.opening, ...moves.waiting].filter((one) => one !== null);
  const starts = useStartOrder(area, view.starters);
  const ordered = starts.ordered;
  const choices = ordered.filter((one) => one.canRun && !one.whole);
  const firstRun = useConnectFirstRun();
  const needsDrawn = needsRead.bothListsRead && view.needs.length > 0;
  const sentences = view.counted
    ? accountSentences({
        stopped: view.stopped.length,
        ready: view.ready.length,
        actsThisWeek: view.actsThisWeek,
        needsShown: needsDrawn,
      })
    : [];
  const disabled = offline || modelOff;
  // Day one is a page with no need, nothing noticed, nothing on the board and nothing
  // done, judged only once the needs and acts are read (`counted`). The account says it has
  // nothing to show only then, when nothing at all is drawn below the box.
  const dayOne =
    view.counted &&
    view.needs.length === 0 &&
    openings.length === 0 &&
    !boardHolds &&
    acts.length === 0;
  useDayOneFocus(field, dayOne && !disabled);
  // An app the right column already invites the user to connect is not offered again at
  // the end of `Start something`. Day one draws no right column, so `Start something` offers it.
  const invitedOnBoard = new Set(
    dayOne
      ? []
      : [...shelves.moneyApps, ...shelves.channels]
          .filter((app) => app.status === "off")
          .map((app) => app.connector ?? app.id),
  );

  const choose = (starter: ListedStarter) => {
    setBox(boxWith(starter));
    nextFrame(() => {
      const el = field.current;
      if (!el) return;
      el.focus({ preventScroll: true });
      el.setSelectionRange(el.value.length, el.value.length);
      const frame = el.closest("form");
      const page = el.closest<HTMLElement>("[data-page-column]");
      if (frame && page && !wholeInView(frame)) bringIntoView(page, { smooth: true });
    });
  };
  const start = (starter: ListedStarter) => {
    startHere(starter.say, starter.id);
  };
  if (needsRead.failed)
    return (
      <Page title={area.label} measure="wide">
        <ReadFailed
          what={workOf(area)}
          onRetry={() => void queries.invalidateQueries({ queryKey: ["executions"] })}
        />
      </Page>
    );
  if (openList)
    return (
      <Page title={area.label} measure="wide">
        <ListOpened
          list={openList}
          now={boardReads.now}
          onClose={closeList}
          onWaiting={(cardId) => navigator.go("approvals", { tab: cardId })}
        />
      </Page>
    );
  const needs = view.needs.slice(0, MOST_NEEDS);
  const gallery = (wide: boolean) => (
    <StartGallery
      area={area}
      starters={ordered}
      connectors={connectors}
      invitedOnBoard={invitedOnBoard}
      documents={documents}
      chats={chats}
      files={boardReads.files}
      subjectOf={(id) => subjectOf(id, boardReads)}
      pinned={starts.pinned}
      isNew={starts.isNew}
      loading={skillsRead.isPending}
      waits={disabled || keysWait}
      wide={wide}
      onPin={(starter) => starts.togglePin(starter.id)}
      onStart={start}
      onChoose={choose}
    />
  );
  return (
    <Page
      title={area.label}
      measure="wide"
      right={
        brief && (
          <Button
            ref={tuneKey}
            type="button"
            variant="ghost"
            size="sm"
            aria-expanded={tuning}
            onClick={() => setTuning((was) => !was)}
          >
            {TUNE.key}
          </Button>
        )
      }
    >
      <WorkLine sentences={sentences} money={moneyOnBoard ? null : view.money} quiet={!dayOne} />
      <div className="flex flex-col gap-2">
        <AreaBox
          area={area}
          choices={choices}
          box={box}
          onBox={setBox}
          disabled={disabled}
          rest={!lit}
          fieldRef={field}
        />
        <AreaPrompt area={area} disabled={disabled} />
      </div>
      {firstRun && (
        <div
          data-first-run=""
          className="flex flex-wrap items-center justify-between gap-3 rounded-paper bg-paper-2 px-4 py-3 shadow-(--shadow-line)"
        >
          <p className="m-0 text-body text-ink-2">{FIRST_RUN}</p>
          <ConnectMail />
        </div>
      )}
      <div
        data-area-page={area.id}
        role="region"
        aria-label={area.label}
        className="flex flex-wrap items-start gap-8"
      >
        <div data-area-work="" className="flex min-w-0 flex-[999_1_520px] flex-col gap-8">
          {!needsRead.bothListsRead ? (
            <div className={CARD_WIDTH}>
              <Skeleton rows={3} height={54} />
            </div>
          ) : (
            needs.length > 0 && (
              <div ref={needsRef} onKeyDown={needsKeys} onFocus={needsFocus} className={CARD_WIDTH}>
                {/* The rest of Needs you is `All N` at the label's right end, where Home's
                    `All 17` sits, not a row under it, so the board's first row stays on the first
                    screen. */}
                <HomeSection
                  label={SECTION.needs}
                  count={view.needs.length}
                  more={
                    view.needs.length > needs.length
                      ? { label: allOf(view.needs.length), go: () => navigator.go("approvals") }
                      : undefined
                  }
                >
                  <NeedsList items={needs} startShut />
                </HomeSection>
              </div>
            )
          )}
          <div
            ref={gridRef}
            onKeyDown={gridKeys}
            onFocus={gridFocus}
            className="relative flex flex-col gap-8"
          >
            {/* An empty grid row, never seen, that says how many tiles a row holds. Placed out of
                the column's flow, so it takes no gap (the fix round, item 1). */}
            <ul
              ref={measure}
              aria-hidden="true"
              className={cn(
                GRID,
                "pointer-events-none absolute inset-x-0 top-0 h-0 overflow-hidden",
              )}
            />
            {tuning && brief && (
              <TuneCard
                brief={brief}
                onClose={() => {
                  setTuning(false);
                  tuneKey.current?.focus({ preventScroll: true });
                }}
              />
            )}
            <Noticed area={area} openings={openings} columns={columns} />
            <UnderWay running={shelves.underWay} progress={boardReads.progress} />
            <AreaBoard area={area} view={view} />
          </div>
          {acts.length > 0 && (
            <div ref={doneRef} onKeyDown={doneKeys} onFocus={doneFocus} className={CARD_WIDTH}>
              <HomeSection label={SECTION.done}>
                <ul className={TRAIL_ROWS}>
                  {acts.map((record) => (
                    <TrailRow
                      key={record.id}
                      record={record}
                      weight="acted"
                      offline={offline}
                      runOpen={false}
                      selected={false}
                      narrow={false}
                      canOpen
                      onOpen={() => navigator.go("trail", { id: record.id })}
                      onCloseRun={() => undefined}
                    />
                  ))}
                  <HomeMore words={ALL_DONE} onOpen={() => navigator.go("trail")} />
                </ul>
              </HomeSection>
            </div>
          )}
        </div>
        {/* One place in the page for Start something, so its kind and Find survive day one ending:
            on day one the column takes a row of its own, the page's whole width, under the work. */}
        <div
          ref={dayOne ? wideRef : sideRef}
          onKeyDown={dayOne ? wideKeys : sideKeys}
          onFocus={dayOne ? wideFocus : sideFocus}
          {...(dayOne ? { "data-area-wide": "" } : { "data-area-side": "" })}
          className={cn(
            "flex min-w-0 flex-col gap-5",
            dayOne ? "grow basis-full" : "flex-[1_1_300px]",
          )}
        >
          {gallery(dayOne)}
          {!dayOne && (
            <>
              <TodaySide meetings={shelves.today} now={boardReads.now} />
              <AppsSide
                id="channels"
                label={SHELF.channels}
                apps={shelves.channels}
                offline={offline}
                now={boardReads.now}
              />
              <AppsSide
                id="moneyApps"
                label={SHELF.moneyApps}
                apps={shelves.moneyApps}
                offline={offline}
                now={boardReads.now}
              />
              <RoutinesSide routines={shelves.routines} now={boardReads.now} />
            </>
          )}
        </div>
      </div>
    </Page>
  );
}

function useDayOneFocus(field: { current: HTMLTextAreaElement | null }, wanted: boolean) {
  const opened = useStore(useNavigator().$nav).opened;
  const comingBackTo = useStore($comingBackTo);
  const done = useRef<number | null>(null);
  useEffect(() => {
    if (done.current === opened || !wanted) return;
    const into = field.current;
    const main = into?.closest("main");
    if (!into || !main) return;
    const startsDrawn = !!main.querySelector("[data-starter-tile]");
    if (comingBackTo !== null && !startsDrawn) return;
    done.current = opened;
    if (comingBackTo !== null && rowLeftDrawn(main)) return;
    if (focusFree(main)) into.focus({ preventScroll: true });
  });
}

function AreaPrompt({ area, disabled }: { area: Area; disabled: boolean }) {
  const modelOff = useModelOff();
  const start = useStartHere(area);
  const ask = area.ask;
  const run = () => {
    if (ask) start(ask, null);
  };
  useSaid(
    ask && !modelOff && !disabled
      ? [{ words: ask, run, effect: "goes", doing: `Asking “${ask}”` }]
      : [],
  );
  if (!ask || modelOff) return null;
  return (
    <div
      role="group"
      aria-label="Things to say"
      className="flex flex-wrap items-center gap-x-1 text-meta text-ink-3"
    >
      <span className="mr-1">Say</span>
      <button
        data-raw="word"
        type="button"
        disabled={disabled}
        onClick={run}
        className="rounded-[6px] px-1 py-0.5 font-medium text-ink transition-colors hover:bg-paper disabled:text-ink-3"
      >
        “{ask}”
      </button>
    </div>
  );
}

export const SalesPage = () => <WorkPage area="sales" />;
export const MarketingPage = () => <WorkPage area="marketing" />;
export const FinancePage = () => <WorkPage area="finance" />;
export const OperationsPage = () => <WorkPage area="operations" />;
