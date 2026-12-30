// An area's page: one lane across Sales, Marketing, Finance and Operations, the place standing at
// its head. Along the lane: what needs the user, decided where it stands, with what Atlas is on,
// today's meetings and what Atlas noticed under it in the same column; the area's own board right
// after, then its other shelves, routines, chats and what is done; and last what can be started
// here and its apps. Short stretches stand over each other (work.css). A stretch with nothing is
// not drawn. The page's box and the starts are one thing, as on the Work page: a start under
// the pointer says its words there, and what is typed there lights the starts it names.
import { useStore } from "@nanostores/react";
import { useRef, useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";
import { connectorId, useConnectors } from "../../api/connectors";
import { useDocuments } from "../../api/documents";
import { useModelOff } from "../../api/health";
import { isNews, useNeeds } from "../../api/needs";
import { useRoutineSuggestions } from "../../api/routines";
import { useSkills } from "../../api/skills";
import { Button } from "../../components/ui/button";
import { WithoutLight } from "../../components/lit-card";
import { Icon } from "../../components/icon";
import { AtlasOut } from "../../components/atlas-out";
import { Empty, Page, ReadFailed, Skeleton } from "../../components/page";
import { Walk, WalkGroup } from "../../components/walk";
import { useRovingList } from "../../components/use-roving-list";
import { nextFrame } from "../../lib/timers";
import { useLaneHeight } from "../../lib/use-lane-height";
import { useSomethingLit } from "../../store/lit-card";
import { useNavigator } from "../../store/nav";
import { useKeysWait, useReachNow } from "../../store/reach";
import { ConnectMail, HomeRow, HomeRows, useConnectFirstRun } from "../home";
import { NeedsList } from "../needs/NeedsList";
import { useChatStores } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { TRAIL_ROWS, TrailRow } from "../trail";
import { type Area, type AreaId, areaById, type ListedStarter } from "./areas";
import { AreaBox, boxWith, EMPTY_BOX, useKeptBox, useStartHere } from "./AreaBox";
import {
  AllKey,
  AppsSide,
  AreaBoard,
  boardHolds as holdsOf,
  boardShelves,
  ListOpened,
  Panel,
  RoutinesSide,
  TodaySide,
  UnderWay,
  useBoardReads,
} from "./board";
import { SHELF } from "./board/board-words";
import { AreaApps, connectTilesFor } from "./ConnectTile";
import { AskFloat, SayOpen } from "../../components/ask-float";
import { openBox } from "../../store/atlas-box";
import { fitsBeside, LANE_UNKNOWN, ROOMY_LANE, SIDES } from "./beside";
import { keepLane } from "./keep-lane";
import { laneFollows, laneKeys } from "./lane-keys";
import { matchStarts } from "./match-starts";
import { nextFor } from "./next-moves";
import { Noticed } from "./Noticed";
import { StartGallery } from "./StartGallery";
import { subjectOf } from "./starter-subject";
import { MOST_NEEDS, useArea } from "./use-area";
import { useStartOrder } from "./use-start-order";
import { WorkLine } from "./WorkLine";
import { useSaid } from "../../components/say";
import { waitingWords } from "../needs/NeedsLine";
import {
  accountSentences,
  ALL,
  allOf,
  AREA_SUBTITLE,
  ASK_WHAT,
  askWhat,
  emptyArea,
  FIRST_RUN,
  SECTION,
  SHOW_FEWER,
  starterPlaceholder,
  WORK,
  workOf,
} from "./work-words";
import "./work.css";

/** The most acts `Done` shows. */
const MOST_DONE = 6;
/** The most chats shown before `All N`. */
const MOST_CHATS = 8;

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
    ref: laneRef,
    onKeyDown: thingKeys,
    onFocus: thingFocus,
  } = useRovingList<HTMLDivElement>({ columns: true });
  const lane = useRef<HTMLDivElement>(null);
  const [measured, laneTall] = useLaneHeight();
  const [kept] = useState(() => (node: HTMLElement | null) => keepLane(node, area.id));
  const field = useRef<HTMLTextAreaElement>(null);
  const [box, setBox] = useKeptBox(`ask:work:${area.id}`, EMPTY_BOX);
  const [hint, setHint] = useState<string | null>(null);
  const startHere = useStartHere(area);
  const chats = useStore(useChatStores().sessions.$sessions).sessions;
  const listId = useStore(navigator.$nav).view?.list || null;
  const boardReads = useBoardReads({ area, view }, { drawn: !needsRead.failed && !listId });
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
      : { crumbs: [[WORK.title, ["work"]], [area.label]] },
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
  // The same words as the area's card on Work, Home and Needs you.
  const waits = waitingWords({
    stops: view.stopped.length,
    all: view.needs.length,
    news: view.needs.filter(isNews).length,
  });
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
  const found = matchStarts(ordered, box.starter ? "" : box.words);

  const choose = (starter: ListedStarter) => {
    setBox(boxWith(starter));
    setHint(null);
    openBox();
    nextFrame(() => {
      const el = field.current;
      if (!el) return;
      el.focus({ preventScroll: true });
      el.setSelectionRange(el.value.length, el.value.length);
    });
  };
  const start = (starter: ListedStarter) => {
    startHere(starter.say, starter.id);
  };
  /** Out of the box: to the start its words name, else to the first thing on the lane. */
  const intoLane = (): boolean => {
    const [best] = [...found].sort((a, b) => b[1] - a[1]);
    const title = best && ordered.find((one) => one.id === best[0])?.title;
    const to = lane.current?.querySelector<HTMLElement>(
      title ? `[data-starter-tile="${CSS.escape(title)}"]` : "[data-roving]:not([disabled])",
    );
    to?.focus();
    return !!to;
  };
  if (needsRead.failed)
    return (
      <Page title={area.label} measure="wide">
        <ReadFailed what={workOf(area)} busy={needsRead.busy} onRetry={needsRead.retry} />
      </Page>
    );
  if (offline && !needsRead.bothListsRead)
    return (
      <Page measure="walk" className="work-page" title={area.label}>
        <div role="region" aria-label={area.label} className="min-h-0 flex-1">
          <AtlasOut />
        </div>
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
  const sides = {
    underWay: <UnderWay key="underWay" running={shelves.underWay} progress={boardReads.progress} />,
    today: <TodaySide key="today" meetings={shelves.today} now={boardReads.now} />,
    noticed: <Noticed key="noticed" area={area} openings={openings} />,
  };
  const beside = fitsBeside(laneTall ?? LANE_UNKNOWN, {
    needs: needs.length,
    underWay: shelves.underWay.length,
    today: shelves.today.length,
    noticed: openings.length,
  });
  const bare =
    dayOne &&
    !skillsRead.isPending &&
    ordered.length === 0 &&
    channelApps.length + moneyApps.length + extraApps.length === 0;
  return (
    <Page
      measure="walk"
      className="work-page"
      title={area.label}
      about={
        <WorkLine
          area={area}
          sentences={sentences}
          money={moneyOnBoard ? null : view.money}
          quiet={!dayOne}
          otherwise={AREA_SUBTITLE[area.id]}
        />
      }
    >
      {firstRun && (
        <div
          data-first-run=""
          className="flex flex-none flex-wrap items-center justify-between gap-3 rounded-paper bg-paper-2 px-4 py-3 shadow-(--shadow-line)"
        >
          <p className="m-0 text-body text-ink-2">{FIRST_RUN}</p>
          <ConnectMail />
        </div>
      )}
      {bare ? (
        <div role="region" aria-label={area.label} className="min-h-0 flex-1">
          <Empty icon={area.icon} title={emptyArea(area)}>
            <Button
              variant="quiet"
              disabled={disabled}
              onClick={() => startHere(askWhat(area), null)}
            >
              {ASK_WHAT}
            </Button>
          </Empty>
        </div>
      ) : (
        <Walk label={area.label} laneClass="work-lane">
          <div
            ref={lane}
            data-area-page={area.id}
            onKeyDownCapture={laneKeys}
            onFocus={laneFollows}
            className="contents"
          >
            <span ref={kept} hidden />
            <span ref={measured} hidden />
            {!needsRead.bothListsRead ? (
              <div className="work-wide pt-11">
                <Skeleton rows={3} height={54} />
              </div>
            ) : (
              needs.length > 0 && (
                <div
                  ref={needsRef}
                  onKeyDown={needsKeys}
                  onFocus={needsFocus}
                  data-area-needs=""
                  className="contents"
                >
                  <WalkGroup
                    name={waits}
                    keys={
                      view.needs.length > needs.length && (
                        <AllKey
                          label={allOf(view.needs.length)}
                          shown={ALL}
                          run={() => navigator.go("approvals")}
                        />
                      )
                    }
                  >
                    <Panel label={waits} light="amber" className="work-needs work-wide">
                      <NeedsList items={needs} startShut />
                    </Panel>
                  </WalkGroup>
                </div>
              )
            )}
            <div ref={laneRef} onKeyDown={thingKeys} onFocus={thingFocus} className="contents">
              {beside.map((id) => sides[id])}
              <AreaBoard
                key="board"
                area={area}
                view={view}
                reads={boardReads}
                shelves={shelves}
                roomy={(laneTall ?? LANE_UNKNOWN) >= ROOMY_LANE}
              />
              {SIDES.filter((id) => !beside.includes(id)).map((id) => sides[id])}
              <RoutinesSide routines={shelves.routines} now={boardReads.now} />
              {areaChats.length > 0 && <AreaChats area={area} chats={areaChats} />}
              {acts.length > 0 && (
                <WalkGroup
                  name={SECTION.done}
                  keys={<AllKey label={ALL} run={() => navigator.go("trail")} />}
                >
                  <Panel label={SECTION.done} className="work-wide px-4 py-1.5">
                    <ul className={TRAIL_ROWS}>
                      {acts.map((record) => (
                        <TrailRow
                          key={record.id}
                          record={record}
                          weight="acted"
                          offline={offline}
                          runOpen={false}
                          selected={false}
                          narrow
                          canOpen
                          onOpen={() => navigator.go("trail", { id: record.id })}
                          onCloseRun={() => undefined}
                        />
                      ))}
                    </ul>
                  </Panel>
                </WalkGroup>
              )}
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
                found={found}
                onHint={(one) =>
                  setHint(one && (one.whole ? one.say : starterPlaceholder(one.say)))
                }
                onPin={(starter) => starts.togglePin(starter.id)}
                onStart={start}
                onChoose={choose}
              />
              <AppsSide id="channels" label={SHELF.channels} apps={channelApps} offline={offline} />
              <AppsSide id="moneyApps" label={SHELF.moneyApps} apps={moneyApps} offline={offline} />
              <AreaApps
                area={area}
                apps={extraApps}
                onOpen={(app) => navigator.go("connectors", { id: connectorId(app) })}
              />
            </div>
          </div>
        </Walk>
      )}
      <AskFloat
        drafted={box.words.trim().length > 0}
        says={hint ? <SayOpen words={hint} /> : <AreaPrompt area={area} disabled={disabled} />}
      >
        <AreaBox
          area={area}
          choices={choices}
          box={box}
          onBox={setBox}
          disabled={disabled}
          rest={!lit}
          hint={hint}
          onUp={intoLane}
          fieldRef={field}
        />
      </AskFloat>
    </Page>
  );
}

function AreaChats({ area, chats }: { area: Area; chats: readonly SessionListEntry[] }) {
  const navigator = useNavigator();
  const [expanded, setExpanded] = useState(false);
  const shown = expanded ? chats : chats.slice(0, MOST_CHATS);
  return (
    <WalkGroup
      name={SECTION.chats}
      count={chats.length}
      keys={
        chats.length > MOST_CHATS && (
          <AllKey
            label={expanded ? SHOW_FEWER : allOf(chats.length)}
            shown={expanded ? SHOW_FEWER : ALL}
            goes={false}
            run={() => setExpanded(!expanded)}
          />
        )
      }
    >
      <Panel label={SECTION.chats} light="dusk" className="work-wide p-1.5">
        <HomeRows>
          {shown.map((chat) => {
            const title = chat.title?.trim() || "New chat";
            const line = chat.preview?.trim() || "";
            return (
              <HomeRow
                key={chat.id}
                lead={<Icon name="chat" className="text-ink-2" />}
                title={title}
                line={line}
                label={title}
                onOpen={() => navigator.go("session", { id: chat.id })}
                listKey={`area-chat:${area.id}:${chat.id}`}
              />
            );
          })}
        </HomeRows>
      </Panel>
    </WalkGroup>
  );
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
    <button
      data-raw="chip"
      type="button"
      disabled={disabled}
      onClick={run}
      className="sun-say disabled:text-ink-3"
    >
      <span className="min-w-0 truncate">{ask}</span>
    </button>
  );
}

export const SalesPage = () => <WorkPage area="sales" />;
export const MarketingPage = () => <WorkPage area="marketing" />;
export const FinancePage = () => <WorkPage area="finance" />;
export const OperationsPage = () => <WorkPage area="operations" />;
