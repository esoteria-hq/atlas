// An area's page: Make's page filled with the user's own work.
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useConnectors } from "../../api/connectors";
import { useDocuments } from "../../api/documents";
import { useModelOff } from "../../api/health";
import { useNeeds } from "../../api/needs";
import { useRoutineSuggestions } from "../../api/routines";
import { useSkills } from "../../api/skills";
import { Page, ReadFailed, Skeleton } from "../../components/page";
import { useRovingList } from "../../components/use-roving-list";
import { bringIntoView, wholeInView } from "../../lib/scroll-into-view";
import { nextFrame } from "../../lib/timers";
import { useGridColumns } from "../../lib/use-columns";
import { useSomethingLit } from "../../store/lit-card";
import { useNavigator } from "../../store/nav";
import { useKeysWait, useReachNow } from "../../store/reach";
import { ConnectMail, HomeMore, HomeSection, useConnectFirstRun } from "../home";
import { NeedsList } from "../needs/NeedsList";
import { $comingBackTo, focusFree, rowLeftDrawn } from "../shell/keep-place";
import { useScreenMeta } from "../shell/screen-meta";
import { TRAIL_ROWS, TrailRow } from "../trail";
import { type Area, type AreaId, areaById, type ListedStarter } from "./areas";
import { AreaBox, type BoxState, boxWith, EMPTY_BOX, useStartHere } from "./AreaBox";
import { AreaBoard, boardHolds as holdsOf, boardShelves, useBoardReads } from "./board";
import { nextFor } from "./next-moves";
import { CARD_WIDTH, Noticed } from "./Noticed";
import { StartChips } from "./StartChips";
import { StartGallery } from "./StartGallery";
import { useStartedHere } from "./started-here";
import { useStarterNew } from "./starter-new";
import { lastUsedAt, orderStarters } from "./starter-order";
import { useStarterPins } from "./starter-pins";
import { subjectOf } from "./starter-subject";
import { useArea } from "./use-area";
import { WorkLine } from "./WorkLine";
import {
  accountSentences,
  ALL_DONE,
  FIRST_RUN,
  allOf,
  GALLERY_NAME,
  SECTION,
  workOf,
} from "./work-words";

const MOST_NEEDS = 2;
const MOST_DONE = 3;

export function WorkPage({ area: id }: { area: AreaId }) {
  const area = areaById(id);
  if (!area) return null;
  return <AreaPage area={area} />;
}

function AreaPage({ area }: { area: Area }) {
  useScreenMeta({ crumbs: [[area.label]] });
  const navigator = useNavigator();
  const queries = useQueryClient();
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
    ref: gridRef,
    onKeyDown: gridKeys,
    onFocus: gridFocus,
  } = useRovingList<HTMLDivElement>({ columns: true });
  const { ref: doneRef, onKeyDown: doneKeys, onFocus: doneFocus } = useRovingList<HTMLDivElement>();
  const measure = useRef<HTMLUListElement>(null);
  const columns = useGridColumns(measure);
  const field = useRef<HTMLTextAreaElement>(null);
  const [box, setBox] = useState<BoxState>(EMPTY_BOX);
  const startHere = useStartHere(area);
  const started = useStartedHere(area.id);
  const pins = useStarterPins(area.id);
  const boardReads = useBoardReads({ area, view });
  const boardHolds = holdsOf(boardReads);
  const shelves = boardShelves(boardReads);
  const moneyOnBoard = shelves.money.length > 0;
  const invitedOnBoard = new Set(
    [...shelves.moneyApps, ...shelves.channels]
      .filter((app) => app.status === "off")
      .map((app) => app.connector ?? app.id),
  );

  const acts = view.acts.slice(0, MOST_DONE);
  const moves = nextFor(area, suggestionsRead.data ?? [], view.starters);
  const openings = [moves.opening, ...moves.waiting].filter((one) => one !== null);
  const [visitStartedAt] = useState(() => Date.now());
  const starterNew = useStarterNew(
    view.starters.map((s) => s.id),
    visitStartedAt,
  );
  const ordered = orderStarters(view.starters, {
    pinned: pins.pinned,
    isNew: starterNew.isNew,
    usedAt: (one) => lastUsedAt(one, started, documents),
  });
  const choices = ordered.filter((one) => one.canRun && !one.whole);
  const firstRun = useConnectFirstRun();
  const needsDrawn = needsRead.loaded && view.needs.length > 0;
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
    acts.length === 0;
  useDayOneFocus(field, dayOne && !disabled);

  const choose = (starter: ListedStarter) => {
    starterNew.opened(starter.id);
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
    starterNew.opened(starter.id);
    startHere(starter.say, starter.id);
  };
  const press = (starter: ListedStarter) =>
    starter.whole && !starter.acts ? start(starter) : choose(starter);
  const toGallery = () => {
    const gallery = document.querySelector<HTMLElement>("main [data-start-gallery]");
    gallery?.querySelector<HTMLElement>("[data-roving]")?.focus({ preventScroll: true });
    if (document.documentElement.dataset.keyboard === undefined)
      gallery
        ?.querySelector<HTMLElement>(`ul[aria-label="${GALLERY_NAME}"]`)
        ?.focus({ preventScroll: true });
    if (gallery) bringIntoView(gallery, { smooth: true });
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
  if (firstRun)
    return (
      <Page title={area.label} measure="wide">
        <div data-first-run="" className="flex flex-col items-start gap-3">
          <p className="m-0 text-body text-ink">{FIRST_RUN}</p>
          <ConnectMail main />
        </div>
      </Page>
    );
  const needs = view.needs.slice(0, MOST_NEEDS);
  return (
    <Page title={area.label} measure="wide">
      <WorkLine
        area={area}
        sentences={sentences}
        money={moneyOnBoard ? null : view.money}
        quiet={boardHolds || needsDrawn}
      />
      <div className="flex flex-col gap-3">
        <AreaBox
          area={area}
          choices={choices}
          box={box}
          onBox={setBox}
          disabled={disabled}
          rest={!lit}
          fieldRef={field}
        />
        {needsRead.loaded && view.counted && !dayOne && (
          <StartChips
            area={area}
            starters={ordered}
            listed={ordered.length}
            waits={disabled || keysWait}
            onPress={press}
            onAll={toGallery}
          />
        )}
      </div>
      <div
        data-area-page={area.id}
        role="region"
        aria-label={area.label}
        className="flex flex-col gap-8"
      >
        {!needsRead.loaded ? (
          <div className={CARD_WIDTH}>
            <Skeleton rows={3} height={54} />
          </div>
        ) : (
          needs.length > 0 && (
            <div ref={needsRef} onKeyDown={needsKeys} onFocus={needsFocus} className={CARD_WIDTH}>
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
          <ul
            ref={measure}
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 top-0 m-0 grid h-0 list-none grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4 overflow-hidden p-0"
          />
          <Noticed area={area} openings={openings} columns={columns} />
          <StartGallery
            area={area}
            starters={ordered}
            connectors={connectors}
            invitedOnBoard={invitedOnBoard}
            documents={documents}
            started={started}
            files={boardReads.files}
            subjectOf={(id) => subjectOf(id, boardReads)}
            pinned={pins.pinned}
            isNew={starterNew.isNew}
            loading={skillsRead.isPending}
            waits={disabled || keysWait}
            columns={columns}
            onPin={(starter) => pins.toggle(starter.id)}
            onStart={start}
            onChoose={choose}
          />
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

export const SalesPage = () => <WorkPage area="sales" />;
export const MarketingPage = () => <WorkPage area="marketing" />;
export const FinancePage = () => <WorkPage area="finance" />;
export const OperationsPage = () => <WorkPage area="operations" />;
