// The Work page, opened by the rail's Work row: every business area on one page. Top to bottom: the
// title, what Work is and, once counted, what needs the user and what Atlas did across the areas;
// one ask box; one `Needs you` across the areas, each row naming its area and opening its thing on
// Needs you; then a card per area: what it does, what needs the user there, what Atlas is on, its
// first three starts, its connected apps and its key to the area's page. Every number is the area
// page's own (`useAreas`), and the starts are in `Start something`'s order. Nothing here wears the
// dot light: no need opens in place. States as an area page's: only a failed read of what needs the
// user errors the page, the first run asks for email, out of reach the box and the starts wait.
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { Connector } from "../../api/connectors";
import { useDocuments } from "../../api/documents";
import { useModelOff } from "../../api/health";
import { type Need, needWords, useNeeds } from "../../api/needs";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { Icon } from "../../components/icon";
import { Page, ReadFailed, SectionLabel, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useKeysWait, useReachNow } from "../../store/reach";
import { CARD_ICON } from "../approvals";
import { logoOf } from "../connectors";
import { ConnectMail, HomeRow, HomeRows, HomeSection, useConnectFirstRun } from "../home";
import { KIND_ICON } from "../needs/NeedsList";
import { startSession, useChatStores } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { type Area, BUSINESS, type ListedStarter, starterMark } from "./areas";
import { useStartHere } from "./AreaBox";
import { doneOf } from "./board/board-words";
import { runningTitle, useWorking } from "./board/RunningTile";
import { useStartStarter } from "./start";
import { useStartedHere, type StartedHere } from "./started-here";
import { useStarterNew } from "./starter-new";
import { lastUsedAt, orderStarters } from "./starter-order";
import { useStarterPins } from "./starter-pins";
import { type AreaView, useAreas } from "./use-area";
import {
  AREA_ABOUT,
  allOf,
  areaStatus,
  BOX_OFFLINE,
  FIRST_RUN,
  inArea,
  openArea,
  SECTION,
  START,
  WORK,
  workStatus,
} from "./work-words";

/** The most rows the page's `Needs you` draws before `All N`. */
const MOST_NEEDS = 5;
/** The starts on an area's card. */
const MOST_STARTS = 3;

const IDS = BUSINESS.map((area) => area.id);

export function WorkOverview() {
  useScreenMeta({ crumbs: [[WORK.title]] });
  const queries = useQueryClient();
  const needsRead = useNeeds();
  const { views, counted } = useAreas(IDS);
  const firstRun = useConnectFirstRun();
  const offline = useReachNow() === "offline";
  const modelOff = useModelOff();
  const keysWait = useKeysWait();
  const disabled = offline || modelOff;

  if (needsRead.failed)
    return (
      <Page title={WORK.title} measure="wide">
        <ReadFailed
          what={WORK.failed}
          onRetry={() => void queries.invalidateQueries({ queryKey: ["executions"] })}
        />
      </Page>
    );
  if (firstRun)
    return (
      <Page title={WORK.title} measure="wide">
        <div data-first-run="" className="flex flex-col items-start gap-3">
          <p className="m-0 text-body text-ink">{FIRST_RUN}</p>
          <ConnectMail main />
        </div>
      </Page>
    );
  // Each area's needs, in Needs you's own order.
  const at = new Map(needsRead.items.map((need, i) => [need.key, i]));
  const waiting = BUSINESS.flatMap((area, i) =>
    (views[i]?.needs ?? []).map((need) => ({ area, need })),
  ).sort((a, b) => (at.get(a.need.key) ?? 0) - (at.get(b.need.key) ?? 0));
  const did = views.reduce((sum, view) => sum + view.actsThisWeek, 0);
  const status = counted ? workStatus(waiting.length, did) : null;
  return (
    <Page title={WORK.title} measure="wide">
      <div className="-mt-6 flex max-w-[640px] flex-col gap-2 max-[760px]:-mt-4">
        <p className="m-0 text-lead text-ink-2">{WORK.about}</p>
        {status && <p className="m-0 text-body text-ink-3">{status}</p>}
      </div>
      <WorkBox disabled={disabled} />
      {!needsRead.loaded ? (
        <Skeleton rows={3} height={54} />
      ) : (
        waiting.length > 0 && <NeedsAcross waiting={waiting} />
      )}
      <section aria-labelledby="work-areas" className="@container flex flex-col gap-3">
        <SectionLabel id="work-areas">{WORK.areas}</SectionLabel>
        <div className="grid grid-cols-1 gap-4 @[856px]:grid-cols-2">
          {BUSINESS.map((area, i) => {
            const view = views[i];
            return view ? (
              <AreaCard
                key={area.id}
                area={area}
                view={view}
                counted={counted}
                waits={disabled || keysWait}
              />
            ) : null;
          })}
        </div>
      </section>
    </Page>
  );
}

/** The page's one ask box: the words start a chat about any area. */
function WorkBox({ disabled }: { disabled: boolean }) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const [words, setWords] = useState("");
  const ready = !disabled && words.trim().length > 0;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (ready && startSession(chat, navigator, words.trim())) setWords("");
  };
  const placeholder = disabled ? BOX_OFFLINE : WORK.box;
  return (
    <AskFrame onSubmit={submit}>
      <PromptField
        aria-label={WORK.boxName}
        data-search-field=""
        placeholder={placeholder}
        disabled={disabled}
        dir="auto"
        value={words}
        onChange={(event) => setWords(event.target.value)}
        className="flex-1 self-center py-2 text-base leading-6"
      />
      <AskSend ready={ready} label={START} rest={false} />
    </AskFrame>
  );
}

/** `Needs you` across the areas: a row each, naming its area, opening its thing on Needs you. */
function NeedsAcross({ waiting }: { waiting: readonly { area: Area; need: Need }[] }) {
  const navigator = useNavigator();
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ fromRest: true });
  const shown = waiting.slice(0, MOST_NEEDS);
  const open = (need: Need) =>
    need.from === "approval"
      ? navigator.go("approvals", { tab: need.part.card.id })
      : navigator.go("approvals", { id: need.work.id });
  return (
    <div ref={ref} onKeyDown={onKeyDown} onFocus={onFocus}>
      <HomeSection
        label={SECTION.needs}
        count={waiting.length}
        more={
          waiting.length > shown.length
            ? { label: allOf(waiting.length), go: () => navigator.go("approvals") }
            : undefined
        }
      >
        <HomeRows>
          {shown.map(({ area, need }) => {
            const { title, line } = needWords(need);
            const stopped = need.when === "now";
            const said = inArea(area, line);
            return (
              <HomeRow
                key={need.key}
                icon={
                  stopped
                    ? "pause"
                    : need.from === "approval"
                      ? CARD_ICON[need.part.card.kind]
                      : KIND_ICON[need.kind]
                }
                title={title}
                line={said}
                label={title}
                description={stopped ? `${said}, Atlas is stopped on this` : said}
                onOpen={() => open(need)}
                listKey={`work:${need.key}`}
              />
            );
          })}
        </HomeRows>
      </HomeSection>
    </div>
  );
}

/** The order `Start something` lists an area's starts in: pinned, new, used, then the table's. */
function useStartOrder(
  area: Area,
  starters: readonly ListedStarter[],
  started: readonly StartedHere[],
) {
  const pins = useStarterPins(area.id);
  const documents = useDocuments().data?.documents ?? [];
  // What counts as new is judged once per visit, as on the area page.
  const [now] = useState(() => Date.now());
  const starterNew = useStarterNew(
    starters.map((one) => one.id),
    now,
  );
  const ordered = orderStarters(starters, {
    pinned: pins.pinned,
    isNew: starterNew.isNew,
    usedAt: (one) => lastUsedAt(one, started, documents),
  });
  return { ordered, opened: starterNew.opened };
}

function AreaCard({
  area,
  view,
  counted,
  waits,
}: {
  area: Area;
  view: AreaView;
  /** What the area counts is read, so its numbers are true. */
  counted: boolean;
  /** Atlas can't be reached, or its model is off: a start does nothing. */
  waits: boolean;
}) {
  const navigator = useNavigator();
  const started = useStartedHere(area.id);
  const { working, progress } = useWorking(started);
  const { ordered, opened } = useStartOrder(area, view.starters, started);
  const startHere = useStartHere(area);
  const startStarter = useStartStarter();
  const starts = ordered.filter((one) => one.canRun).slice(0, MOST_STARTS);
  const running = started.find((one) => one.session && working.has(one.session));
  const runProgress = running?.session ? progress.get(running.session) : undefined;
  const count = view.needs.length;
  const status = counted ? areaStatus(count, view.actsThisWeek) : null;
  // A start that only reads begins here and is placed in the area, as on its page; one that waits
  // for more words or acts in another app opens a new chat with its words, as ⌘K's starts do.
  const press = (starter: ListedStarter) => {
    if (waits) return;
    opened(starter.id);
    if (starter.whole && !starter.acts) startHere(starter.say, starter.id);
    else startStarter(starter);
  };
  return (
    <article
      aria-label={area.label}
      data-work-card={area.id}
      className="flex flex-col gap-3.5 rounded-sheet bg-paper-2 p-5 shadow-(--shadow-card)"
    >
      <div className="flex items-center gap-3">
        <span
          aria-hidden="true"
          className="grid size-10 flex-none place-items-center rounded-paper bg-ink text-paper-2"
        >
          <Icon name={area.icon} />
        </span>
        <div className="flex min-w-0 flex-1 flex-col">
          <h3 className="m-0 text-title font-bold text-ink">{area.label}</h3>
          {status && <span className="text-meta text-ink-3">{status}</span>}
        </div>
        {count > 0 && (
          <span
            aria-hidden="true"
            data-work-count=""
            className="grid h-5 min-w-5 place-items-center rounded-full bg-ink px-1.5 text-faint font-medium text-paper-2 tabular-nums"
          >
            {count}
          </span>
        )}
      </div>
      <p className="m-0 text-body text-ink-2">{AREA_ABOUT[area.id]}</p>
      {running && (
        <button
          type="button"
          data-raw="tile"
          data-work-running=""
          data-working=""
          onClick={() => navigator.go("session", { id: running.session ?? undefined })}
          className="flex flex-col gap-2 rounded-inset bg-paper px-3.5 py-3 text-left hover:bg-paper-3"
        >
          <span className="flex min-w-0 items-center gap-2">
            <span className="flex-none rounded-md bg-work-soft px-2 py-0.5 text-faint font-medium text-work">
              {WORK.onIt}
            </span>
            <span className="min-w-0 truncate text-meta font-medium text-ink">
              {runningTitle(area, running)}
            </span>
          </span>
          {runProgress && runProgress.done !== null && runProgress.total !== null && (
            <span
              role="progressbar"
              aria-label={doneOf(runProgress.done, runProgress.total)}
              aria-valuemin={0}
              aria-valuemax={runProgress.total}
              aria-valuenow={runProgress.done}
              className="block h-1 overflow-hidden rounded-full bg-paper-3"
            >
              <span
                className="block h-full origin-left rounded-full bg-work"
                style={{ transform: `scaleX(${runProgress.done / runProgress.total})` }}
              />
            </span>
          )}
        </button>
      )}
      {starts.length > 0 && (
        <div className="flex flex-col gap-2">
          <span className="text-faint font-medium text-ink-3">{WORK.start}</span>
          <div className="flex flex-wrap gap-1.5">
            {starts.map((one) => (
              <Button
                key={one.id}
                type="button"
                variant="start"
                size="sm"
                data-work-start=""
                aria-disabled={waits || undefined}
                onClick={() => press(one)}
              >
                <Icon name={starterMark(area, one)} size="s" />
                {one.title}
              </Button>
            ))}
          </div>
        </div>
      )}
      <div className="mt-auto flex flex-wrap items-center justify-between gap-2.5 border-t border-hair-2 pt-3">
        <Apps apps={view.connected} />
        <Button type="button" variant="soft" size="sm" onClick={() => navigator.go(area.id)}>
          {openArea(area)}
          <Icon name="right" size="xs" />
        </Button>
      </div>
    </article>
  );
}

/** The apps connected for an area: each one's mark, then their names. */
function Apps({ apps }: { apps: readonly Connector[] }) {
  if (apps.length === 0) return <span />;
  return (
    <span className="flex min-w-0 items-center gap-1.5 text-meta text-ink-3">
      {apps.slice(0, 4).map((app) => (
        <AppLogo key={app.id} app={app} />
      ))}
      <span className="ml-1 min-w-0 truncate">{apps.map((app) => app.name).join(", ")}</span>
    </span>
  );
}

function AppLogo({ app }: { app: Connector }) {
  const logo = logoOf(app.connector ?? app.id);
  return (
    <span
      aria-hidden="true"
      className={cn(
        "grid size-6 flex-none place-items-center rounded-md bg-ink text-paper-2",
        !logo && "text-label font-medium",
      )}
    >
      {logo ? (
        <svg viewBox="0 0 24 24" fill="currentColor" className="size-3.5">
          <path d={logo.d} />
        </svg>
      ) : (
        (app.monogram || app.name).slice(0, 2)
      )}
    </span>
  );
}
