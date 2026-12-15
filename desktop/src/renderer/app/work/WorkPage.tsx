// An area's page: uniform full-width single-column rhythm across Sales, Marketing, Finance, and
// Operations. Top to bottom: title and one-line subtitle, account/money line (`WorkLine`), the ask
// box, the live work band (`Needs you`, `Atlas noticed`, `Under way`, area board shelves, `Today`
// and `Routines`, `Done`), a full-width 3-column `Start something` grid with category tabs, and a
// dedicated `Apps` strip below. A part with nothing is not drawn.
import { useStore } from "@nanostores/react";
import { useEffect, useRef, useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";
import { connectorId, useConnectors } from "../../api/connectors";
import { useDocuments } from "../../api/documents";
import { useModelOff } from "../../api/health";
import { $openNeedKey, useNeeds } from "../../api/needs";
import { useRoutineSuggestions } from "../../api/routines";
import { useSalesSummary } from "../../api/sales";
import { useSkills } from "../../api/skills";
import { WithoutLight } from "../../components/lit-card";
import { Page, ReadFailed, Skeleton } from "../../components/page";
import { useRovingList } from "../../components/use-roving-list";
import { bringIntoView, wholeInView } from "../../lib/scroll-into-view";
import { nextFrame } from "../../lib/timers";
import { useGridColumns } from "../../lib/use-columns";
import { cn } from "../../lib/utils";
import { useSomethingLit } from "../../store/lit-card";
import { useNavigator } from "../../store/nav";
import { useKeysWait, useReachNow } from "../../store/reach";
import { ConnectMail, HomeMore, HomeRow, HomeRows, HomeSection, useConnectFirstRun } from "../home";
import { GRID } from "../make";
import { NeedsList } from "../needs/NeedsList";
import { NeedsReadyBar } from "../needs/NeedsReadyBar";
import { useChatStores } from "../session";
import { $comingBackTo, focusFree, rowLeftDrawn } from "../shell/keep-place";
import { useScreenMeta } from "../shell/screen-meta";
import { TRAIL_ROWS, TrailRow } from "../trail";
import { type Area, type AreaId, areaById, type ListedStarter } from "./areas";
import { AreaBox, type BoxState, boxWith, EMPTY_BOX, useStartHere } from "./AreaBox";
import {
  AppsSide,
  AreaBoard,
  AreaEmptyPreview,
  boardHolds as holdsOf,
  boardShelves,
  ListOpened,
  RoutinesSide,
  SalesKpiLine,
  TodaySide,
  UnderWay,
  useBoardReads,
} from "./board";
import { SHELF } from "./board/board-words";
import { AreaApps, connectTilesFor } from "./ConnectTile";
import { nextFor } from "./next-moves";
import { CARD_WIDTH, Noticed } from "./Noticed";
import { StartGallery } from "./StartGallery";
import { subjectOf } from "./starter-subject";
import { MOST_NEEDS, useArea } from "./use-area";
import { useStartOrder } from "./use-start-order";
import { WorkLine } from "./WorkLine";
import { useSaid } from "../../components/say";
import {
  accountSentences,
  ALL_DONE,
  allOf,
  AREA_SUBTITLE,
  FIRST_RUN,
  SECTION,
  SHOW_FEWER,
  workOf,
} from "./work-words";

/** The most acts `Done` shows. */
const MOST_DONE = 3;
/** The most chats shown before expanding with `All N`. */
const MOST_CHATS = 5;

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
  const view = useArea(area.id);
  const needsRead = useNeeds();
  const openNeedKey = useStore($openNeedKey);
  const connectors = useConnectors().data?.connectors ?? [];
  const documents = useDocuments().data?.documents ?? [];
  const skillsRead = useSkills();
  const suggestionsRead = useRoutineSuggestions();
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
  const {
    ref: wideRef,
    onKeyDown: wideKeys,
    onFocus: wideFocus,
  } = useRovingList<HTMLDivElement>({ columns: true });
  const {
    ref: appsRef,
    onKeyDown: appsKeys,
    onFocus: appsFocus,
  } = useRovingList<HTMLDivElement>({ columns: true });
  const measure = useRef<HTMLUListElement>(null);
  const columns = useGridColumns(measure);
  const field = useRef<HTMLTextAreaElement>(null);
  const [box, setBox] = useState<BoxState>(EMPTY_BOX);
  const startHere = useStartHere(area);
  const chats = useStore(useChatStores().sessions.$sessions).sessions;
  const listId = useStore(navigator.$nav).view?.list || null;
  const boardReads = useBoardReads({ area, view }, { drawn: !needsRead.failed && !listId });
  const salesSummary =
    useSalesSummary(area.id === "sales" && !needsRead.failed && !listId).data ?? null;
  const boardHolds = holdsOf(boardReads);
  const openList = listId ? (boardReads.prospectLists?.find((l) => l.id === listId) ?? null) : null;
  const closeList = () => {
    navigator.remember({ list: "" });
    nextFrame(() =>
      document
        .querySelector<HTMLElement>(`[data-tile-id="${CSS.escape(listId ?? "")}"]`)
        ?.focus({ preventScroll: true }),
    );
  };
  useScreenMeta(
    openList
      ? { crumbs: [[area.label], [openList.name]], back: closeList }
      : { crumbs: [[area.label]] },
  );
  const shelves = boardShelves(boardReads);
  const moneyOnBoard = shelves.money.length > 0;
  const underWayIds = new Set(shelves.underWay.map((chat) => chat.id));
  const areaChats = chats.filter((chat) => chat.area === area.id && !underWayIds.has(chat.id));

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
  const dayOne =
    view.counted &&
    view.needs.length === 0 &&
    openings.length === 0 &&
    !boardHolds &&
    areaChats.length === 0 &&
    acts.length === 0;
  useDayOneFocus(field, dayOne && !disabled);

  const shownOnShelf = new Set([...shelves.moneyApps, ...shelves.channels].map(connectorId));
  const connectApps = connectTilesFor(area, ordered, connectors, shownOnShelf);
  const channelApps =
    shelves.channels.length > 0
      ? [...shelves.channels, ...connectApps.map((item) => item.app)]
      : [];
  const moneyApps =
    shelves.moneyApps.length > 0
      ? [...shelves.moneyApps, ...connectApps.map((item) => item.app)]
      : [];
  const extraApps =
    shelves.channels.length === 0 && shelves.moneyApps.length === 0 ? connectApps : [];
  const hasScheduleOrRoutines = shelves.today.length > 0 || shelves.routines.length > 0;
  const hasApps = channelApps.length > 0 || moneyApps.length > 0 || extraApps.length > 0;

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
        <ReadFailed what={workOf(area)} busy={needsRead.busy} onRetry={needsRead.retry} />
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
  const activeNeed = openNeedKey ? needs.find((one) => one.key === openNeedKey) : undefined;
  const subtitle = AREA_SUBTITLE[area.id];
  const hasLiveWork =
    !needsRead.bothListsRead ||
    needs.length > 0 ||
    openings.length > 0 ||
    shelves.underWay.length > 0 ||
    boardHolds ||
    areaChats.length > 0 ||
    hasScheduleOrRoutines ||
    acts.length > 0;
  return (
    <Page
      measure="wide"
      head={
        <div className="flex min-w-0 flex-col gap-1">
          <h1
            tabIndex={-1}
            className="m-0 font-display text-page [overflow-wrap:anywhere] outline-none max-[760px]:text-page-narrow"
          >
            {area.label}
          </h1>
          {subtitle && <p className="m-0 text-body text-ink-3">{subtitle}</p>}
        </div>
      }
    >
      <WorkLine
        area={area}
        sentences={sentences}
        money={moneyOnBoard ? null : view.money}
        quiet={!dayOne}
      />
      {area.id === "sales" && <SalesKpiLine summary={salesSummary} />}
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
        className="flex flex-col gap-8"
      >
        {hasLiveWork && (
          <div data-area-work="" className="flex min-w-0 flex-col gap-8">
            {!needsRead.bothListsRead ? (
              <div className={CARD_WIDTH}>
                <Skeleton rows={3} height={54} />
              </div>
            ) : (
              needs.length > 0 && (
                <div
                  ref={needsRef}
                  onKeyDown={needsKeys}
                  onFocus={needsFocus}
                  className={CARD_WIDTH}
                >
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
              className="relative flex flex-col gap-8 empty:hidden"
            >
              <ul
                ref={measure}
                aria-hidden="true"
                className={cn(
                  GRID,
                  "pointer-events-none absolute inset-x-0 top-0 h-0 overflow-hidden",
                )}
              />
              <Noticed area={area} openings={openings} columns={columns} />
              <UnderWay running={shelves.underWay} progress={boardReads.progress} />
              <AreaBoard area={area} view={view} reads={boardReads} shelves={shelves} />
            </div>
            {hasScheduleOrRoutines && (
              <div
                className={cn(
                  "grid grid-cols-1 gap-4",
                  shelves.today.length > 0 &&
                    shelves.routines.length > 0 &&
                    "min-[760px]:grid-cols-2",
                )}
              >
                <TodaySide meetings={shelves.today} now={boardReads.now} />
                <RoutinesSide routines={shelves.routines} now={boardReads.now} />
              </div>
            )}
            {areaChats.length > 0 && <AreaChats area={area} chats={areaChats} />}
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
        )}
        {dayOne && <AreaEmptyPreview area={area} onConnect={() => navigator.go("connectors")} />}
        <div
          ref={wideRef}
          onKeyDown={wideKeys}
          onFocus={wideFocus}
          data-area-wide=""
          className="flex min-w-0 flex-col gap-5"
        >
          <StartGallery
            area={area}
            starters={ordered}
            connectors={connectors}
            documents={documents}
            chats={chats}
            files={boardReads.files}
            subjectOf={(id) => subjectOf(id, boardReads)}
            pinned={starts.pinned}
            isNew={starts.isNew}
            loading={skillsRead.isPending}
            waits={disabled || keysWait}
            onPin={(starter) => starts.togglePin(starter.id)}
            onStart={start}
            onChoose={choose}
          />
        </div>
        {hasApps && (
          <div
            ref={appsRef}
            onKeyDown={appsKeys}
            onFocus={appsFocus}
            className="flex min-w-0 flex-col gap-6"
          >
            <AppsSide
              id="channels"
              label={SHELF.channels}
              apps={channelApps}
              offline={offline}
              now={boardReads.now}
            />
            <AppsSide
              id="moneyApps"
              label={SHELF.moneyApps}
              apps={moneyApps}
              offline={offline}
              now={boardReads.now}
            />
            <AreaApps
              area={area}
              apps={extraApps}
              onOpen={(app) => navigator.go("connectors", { id: connectorId(app) })}
            />
          </div>
        )}
      </div>
      {needsRead.bothListsRead && activeNeed && <NeedsReadyBar need={activeNeed} />}
    </Page>
  );
}

function AreaChats({ area, chats }: { area: Area; chats: readonly SessionListEntry[] }) {
  const navigator = useNavigator();
  const [expanded, setExpanded] = useState(false);
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>();
  const shown = expanded ? chats : chats.slice(0, MOST_CHATS);
  const more =
    chats.length > MOST_CHATS
      ? { label: expanded ? SHOW_FEWER : allOf(chats.length), go: () => setExpanded(!expanded) }
      : undefined;
  return (
    <div ref={ref} onKeyDown={onKeyDown} onFocus={onFocus} className={CARD_WIDTH}>
      <HomeSection label={SECTION.chats} count={chats.length} more={more}>
        <HomeRows>
          {shown.map((chat) => {
            const title = chat.title?.trim() || "New chat";
            const line = chat.preview?.trim() || "";
            return (
              <HomeRow
                key={chat.id}
                icon="chat"
                title={title}
                line={line}
                label={title}
                onOpen={() => navigator.go("session", { id: chat.id })}
                listKey={`area-chat:${area.id}:${chat.id}`}
              />
            );
          })}
        </HomeRows>
      </HomeSection>
    </div>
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
