// Routines: the week as a strip of time with every run on it, and under it, side by side, the
// user's routines, what Atlas suggests, Atlas's own and ideas to start from.
import { Fragment, type KeyboardEvent, use, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { EngineContext } from "../../api/engine-context";
import {
  type Routine,
  type RoutineSuggestion,
  type RoutineTemplate,
  ROUTINES_KEY,
  type RoutinesRead,
  useRoutineRuns,
  useRoutineRunsAhead,
  useRoutines,
  useRoutineSuggestions,
  useRoutineTemplates,
} from "../../api/routines";
import { useConnectors } from "../../api/connectors";
import { useCustomMcp } from "../../api/custom-mcp";
import { useLocalConnectors } from "../../api/local-connectors";
import { useRepZone } from "../../api/settings";
import { type CardWorth, figure } from "../../api/worth";
import { Money } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { OutOfDateNote } from "../../components/out-of-date";
import { Page, ReadFailed, Skeleton } from "../../components/page";
import { type Sayable, SayingBars, useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { useRovingList } from "../../components/use-roving-list";
import { useToastFloor } from "../../components/toast";
import { Walk } from "../../components/walk";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { timeAt } from "../../lib/time-typed";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import type { SetupSeed } from "../../store/routine-setup-drafts";
import { REVEALED } from "../shell/reveal-row";
import { useScreenMeta } from "../shell/screen-meta";
import { useWatchedApps } from "../trail";
import { AtlasOwn, OWN_MARKS } from "./AtlasOwn";
import { CardGroup } from "./CardGroup";
import { focusOn } from "./focus-on";
import { CommerceSection } from "./CommerceSection";
import { MORNING_BRIEF, useMorningTimeSet } from "./MorningBrief";
import { NewRoutine } from "./NewRoutine";
import { RoutineRow } from "./RoutineCards";
import { ConfirmDelete, RoutineMenu, Tag } from "./RoutineRows";
import { routineLooks } from "./routine-looks";
import { RunNote } from "./RunNote";
import { RoutineRuns } from "./RoutineSheets";
import { Ideas, SayBox, ideasFrom } from "./RoutineStarts";
import { Suggested } from "./SuggestedRows";
import {
  PAGE_WORDS,
  lastRunWords,
  nextWhen,
  runRows,
  saidClock,
  soonestOf,
  totalsOf,
  waitsOnShelf,
} from "./routine-words";
import { timetableOf } from "./rhythm";
import {
  type Clock,
  type Stood,
  clockOf,
  cronAt,
  isMovable,
  pulledClock,
  standsOf,
  triggerAt,
} from "./runs-ahead";
import { useRunReviews } from "./use-run-reviews";
import { $noted, $pull } from "./week-lit";
import { cardOf, WeekStrip } from "./WeekStrip";
import {
  useAnnounceAdded,
  useFixRoutine,
  useMoveRoutine,
  useResetRoutineMemory,
  useRoutineSwitches,
  useRunNow,
  useSaveRoutine,
  useSuggestionMoves,
} from "./use-routine-changes";

const CLOCK_MS = 30_000;

type Composer = {
  edit?: Routine;
  start?: "say" | "templates";
  seed?: SetupSeed;
  suggestion?: RoutineSuggestion;
};
type Open = { what: "new"; composer: Composer } | { what: "runs"; id: string } | null;

export function RoutinesPage() {
  useScreenMeta({ crumbs: [["Routines"]] });
  const read = useRoutines();
  const queries = useQueryClient();
  const fromEngine =
    !!read.data && read.isSuccess && queries.getQueryState(ROUTINES_KEY)?.isInvalidated === false;
  const page = useRoutinesPage(read.data, fromEngine);
  const { mine } = page;
  const nav = useStore(useNavigator().$nav);
  const [openedFor, setOpenedFor] = useState<string | null>(null);
  const linked = nav.tab === "edit" ? mine?.find((item) => item.id === nav.id) : undefined;
  const viewLinked =
    nav.tab !== "edit" && nav.id ? page.rows?.find((item) => item.id === nav.id) : undefined;
  if (linked && openedFor !== linked.id) {
    setOpenedFor(linked.id);
    page.compose({ edit: linked });
  } else if (viewLinked && openedFor !== viewLinked.id) {
    setOpenedFor(viewLinked.id);
    page.setOpen({ what: "runs", id: viewLinked.id });
  }
  const suggestionsRead = useRoutineSuggestions();
  const suggested = suggestionsRead.data ?? [];
  const templates = useRoutineTemplates().data ?? [];
  const offers = useSuggestionMoves();
  const [menu, setMenu] = useState(false);
  const settled = useOnceTrue(read.isError || !!read.data) && !suggestionsRead.isPending;
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true, inPageOrder: true, columns: true });
  const pick = (t: RoutineTemplate) =>
    page.compose({ seed: { sentence: t.sentence, name: t.name, slot: `template:${t.id}` } });
  const ideas = ideasFrom(templates, page.rows ?? []);
  const ideaCards = (
    <Ideas
      ideas={ideas}
      all={templates.length}
      onPick={pick}
      onAll={() => page.compose({ start: "templates" })}
    />
  );
  return (
    <Page
      title="Routines"
      measure="walk"
      about={settled ? <Summary page={page} worth={read.data?.worth ?? []} /> : undefined}
      right={
        <Button size="sm" variant="quiet" onClick={() => page.compose({})}>
          <Icon name="plus" size="xs" />
          New routine
        </Button>
      }
    >
      {settled ? (
        <>
          <Week page={page} />
          <Walk label="Routines">
            <div
              ref={walkRef}
              onKeyDown={(event) => {
                if (!toWeek(event)) walkKeys(event);
              }}
              onFocus={walkFocus}
              className="contents"
            >
              <CardGroup
                name={PAGE_WORDS.yours}
                anchor="your-routines"
                count={mine?.length || undefined}
              >
                <YourRoutines
                  page={page}
                  failed={read.isError}
                  starts={suggested.length > 0 || ideas.length > 0}
                  onRetry={() => void read.refetch()}
                />
              </CardGroup>
              <Suggested
                list={suggested}
                moves={{
                  ...offers,
                  change: (suggestion) => page.compose({ suggestion }),
                }}
              />
              {/* With none yet, somewhere to start stands before what Atlas does by itself. */}
              {!mine?.length && ideaCards}
              <CommerceSection />
              <AtlasOwn
                rows={page.builtIns ?? []}
                known={!!page.builtIns}
                now={page.now}
                zone={page.zone}
                lastOf={page.last}
                nextOf={page.next}
                onSet={page.switches.set}
                onLatest={(r) => page.setOpen({ what: "runs", id: r.id })}
                onAhead={page.ahead}
                onConnect={page.connect}
              />
              {!!mine?.length && ideaCards}
              <ReadableApps />
            </div>
          </Walk>
          <RuleFloor />
        </>
      ) : (
        <div className="flex-1">
          <Skeleton rows={3} height={44} />
        </div>
      )}
      <Phrases say={examplePhrases(page)} />
      {/* The say box holds the app map's "templates" anchor, so a link to templates
          (`#atlas/routines/templates`) opens the composer's Templates tab. */}
      <div
        data-ui-anchor="templates"
        className="contents"
        ref={(row) => {
          if (!row) return;
          const open = () => page.compose({ start: "templates" });
          row.addEventListener(REVEALED, open);
          return () => row.removeEventListener(REVEALED, open);
        }}
      >
        <SayBox
          templates={templates}
          menu={menu}
          onMenu={setMenu}
          onSay={(sentence) => page.compose(sentence ? { seed: { sentence } } : {})}
          onPick={pick}
        />
      </div>
      <Layers page={page} runsUnread={!!read.data?.runsUnread} />
    </Page>
  );
}

/** A toast stands over the lane's rule, never on it. */
function RuleFloor() {
  const floor = useRef<HTMLDivElement>(null);
  useToastFloor(floor);
  return <div ref={floor} aria-hidden="true" className="routine-floor" />;
}

/** Up from a card goes to its next run on the strip above. */
function toWeek(event: KeyboardEvent<HTMLElement>): boolean {
  if (event.key !== "ArrowUp" || !(event.target instanceof HTMLElement)) return false;
  if (event.metaKey || event.ctrlKey || event.altKey) return false;
  if (!event.target.matches("[data-roving]")) return false;
  const card = event.target.closest<HTMLElement>("[data-of]");
  const over = card?.previousElementSibling;
  // Under another card, up is that card.
  if (over instanceof HTMLElement && over.offsetLeft === card?.offsetLeft) return false;
  const id = card?.dataset.of;
  const runs = [...document.querySelectorAll<HTMLElement>("[data-run]")].filter(
    (one) => one.dataset.runOf === id && one.dataset.kind !== "ghost",
  );
  const run = runs.find((one) => one.dataset.kind === "ahead") ?? runs.at(-1);
  if (!run) return false;
  event.preventDefault();
  run.focus();
  return true;
}

/** The strip over the lane, and the note a press on one of its runs opens. */
function Week({ page }: { page: RoutinesPageMoves }) {
  const { now, zone } = page;
  const pull = useStore($pull);
  const [noted, setNoted] = useState<{ run: Stood; at: DOMRect } | null>(null);
  const move = useMoveRoutine();
  const setMorning = useMorningTimeSet();
  const reviewOf = useRunReviews();
  const navigator = useNavigator();
  const rows = page.rows ?? [];
  const find = (id: string) => rows.find((r) => r.id === id);
  const at = now.getTime();
  const stood = rows.flatMap((r) =>
    standsOf(r, routineLooks(r, OWN_MARKS[r.id]), at, zone, pull?.id === r.id ? pull.clock : null),
  );
  const morning = (r: Routine | undefined) => r?.id === MORNING_BRIEF && !!setMorning;
  const movable = (id: string): Clock | null => {
    const r = find(id);
    if (!r || !(isMovable(r) || (morning(r) && r.on))) return null;
    const clock = clockOf(r, zone);
    return clock?.kind === "cron" && timetableOf(clock.cron)?.at.length !== 1 ? null : clock;
  };
  const drop = async (r: Routine, clock: Clock) => {
    $pull.set({ id: r.id, clock, saving: true });
    const trigger = r.schedule?.trigger;
    if (morning(r) && clock.kind === "cron")
      await setMorning?.(timeAt(timetableOf(clock.cron)?.at[0] ?? 0));
    else {
      const to = trigger && triggerAt(trigger, clock);
      if (to) await move(r.id, to, saidClock(clock, now, zone));
    }
    $pull.set(null);
  };
  const r = noted ? find(noted.run.of) : undefined;
  return (
    <>
      <WeekStrip
        stood={stood}
        now={at}
        zone={zone}
        openKey={noted?.run.key ?? null}
        hands={{
          clockOf: movable,
          pulled: (run, clock, to) => {
            const next = pulledClock(clock, run.at, to, at);
            // The brief comes every day: only its hour is the user's.
            return morning(find(run.of)) && clock.kind === "cron" && next.kind === "cron"
              ? {
                  ...clock,
                  cron: cronAt(clock.cron, timetableOf(next.cron)?.at[0] ?? 0) ?? clock.cron,
                }
              : next;
          },
          said: (clock) => saidClock(clock, now, zone),
          drop: (run, clock) => {
            const r = find(run.of);
            if (r) void drop(r, clock);
          },
          open: (run, at) => {
            cardOf(run.of)?.scrollIntoView({
              behavior: prefersReducedMotion() ? "auto" : "smooth",
              block: "nearest",
              inline: "nearest",
            });
            $noted.set(run.of);
            setNoted({ run, at });
          },
        }}
      />
      {noted && r && (
        <RunNote
          key={noted.run.key}
          run={noted.run}
          at={noted.at}
          r={r}
          now={now}
          zone={zone}
          clock={movable(r.id)}
          timeOnly={morning(r)}
          onMove={(clock) => void drop(r, clock)}
          onRun={r.running ? undefined : () => void page.runNow(r)}
          onEdit={r.builtIn ? undefined : () => page.compose({ edit: r })}
          onRuns={() => page.setOpen({ what: "runs", id: r.id })}
          review={noted.run.run?.refs?.taskId ? reviewOf(noted.run.run.refs.taskId) : undefined}
          onReview={(review) => navigator.go("approvals", review)}
          onDocument={(id) => navigator.go("documents", { id })}
          onClose={() => setNoted(null)}
        />
      )}
    </>
  );
}

function useOnceTrue(now: boolean): boolean {
  const [held, setHeld] = useState(now);
  if (now && !held) setHeld(true);
  return held || now;
}

/** The one line under the title: which of the user's runs next, and what the month put in play. */
function Summary({ page, worth }: { page: RoutinesPageMoves; worth: readonly CardWorth[] }) {
  const soonest = soonestOf(page.mine ?? []);
  const found = totalsOf(worth);
  if (!soonest && !found.length) return null;
  return (
    <p className="routine-about">
      {soonest && (
        <span className="routine-next">
          {`Your next is ${soonest.name}, ${page.next(soonest)}`}
          {found.length > 0 && " · "}
        </span>
      )}
      {found.length > 0 && (
        <span className="routine-worth">
          {found.map((w, i) => (
            <Fragment key={`${w.book} ${w.other?.currency ?? ""}`}>
              {i > 0 && (i === found.length - 1 ? " and " : ", ")}
              <Money book={w.book} figure={figure(w)} word className="text-meta" />
            </Fragment>
          ))}
          {" in play this month"}
        </span>
      )}
    </p>
  );
}

function useRoutinesPage(data: RoutinesRead | undefined, readAfterMount: boolean) {
  const now = new Date(useNow(CLOCK_MS));
  const zone = useRepZone();
  const switches = useRoutineSwitches();
  const rows = data ? switches.shown(data.routines) : null;
  const mine = rows?.filter((r) => !r.builtIn) ?? null;
  const [open, setOpen] = useState<Open>(null);
  const [asking, setAsking] = useState<Routine | null>(null);
  const [fresh, setFresh] = useAnnounceAdded(mine, switches.unadd, readAfterMount, zone);
  const runs = useRunNow();
  const resetMemory = useResetRoutineMemory();
  const fix = useFixRoutine();
  const navigator = useNavigator();
  return {
    fix: (r: Routine, answer?: string) =>
      r.stuck?.fix === "connect"
        ? navigator.go("connectors", r.stuck.connector ? { id: r.stuck.connector } : undefined)
        : void fix(r, answer),
    connect: (r: Routine) => {
      const shelf = waitsOnShelf(r);
      navigator.go("connectors", shelf ? { tab: shelf } : undefined);
    },
    now,
    zone,
    switches,
    rows,
    mine,
    builtIns: rows?.filter((r) => r.builtIn) ?? null,
    open,
    setOpen,
    ahead: useRoutineRunsAhead(),
    asking,
    setAsking,
    fresh,
    setFresh,
    runNow: runs.run,
    resetMemory,
    nothingToRun: runs.nothing,
    connectToRun: runs.connect,
    save: useSaveRoutine(setFresh),
    last: (r: Routine) => lastRunWords(r, now, zone),
    next: (r: Routine) => (r.next ? nextWhen(r.next, now, zone) : null),
    compose: (composer: Composer = {}) => setOpen({ what: "new", composer }),
  };
}

type RoutinesPageMoves = ReturnType<typeof useRoutinesPage>;

function examplePhrases(page: RoutinesPageMoves): Sayable[] {
  const mine = page.mine ?? [];
  const switched = mine.find((r) => !r.on) ?? mine[0];
  if (!switched) return [];
  const runnable = mine.filter((r) => r.on && r.hasRuns);
  const run = runnable.find((r) => r.id !== switched.id) ?? runnable[0];
  const turn = switched.on ? "off" : "on";
  return [
    {
      words: `Turn ${turn} ${switched.name}`,
      run: () => page.switches.set(switched, !switched.on),
      effect: "changes",
      doing: `Turning ${turn} ${switched.name}`,
    },
    ...(run
      ? [
          {
            words: `Run ${run.name} now`,
            run: () => void page.runNow(run),
            effect: "goes" as const,
            doing: `Running ${run.name}`,
          },
        ]
      : []),
  ];
}

function YourRoutines({
  page,
  failed,
  starts,
  onRetry,
}: {
  page: RoutinesPageMoves;
  failed: boolean;
  /** Something to start from stands beside them. */
  starts: boolean;
  onRetry: () => void;
}) {
  const { mine } = page;
  if (mine?.length)
    return mine.map((r) => (
      <RoutineRow
        key={r.id}
        r={r}
        now={page.now}
        zone={page.zone}
        last={page.last(r)}
        next={page.next(r)}
        fresh={page.fresh === r.id}
        onOpen={() => page.setOpen({ what: "runs", id: r.id })}
        onAhead={() => page.ahead(r)}
        onSet={(on) => page.switches.set(r, on)}
        onFix={(answer) => page.fix(r, answer)}
        onRun={() => void page.runNow(r)}
        menu={
          <RoutineMenu
            r={r}
            onEdit={() => page.compose({ edit: r })}
            onRun={() => void page.runNow(r)}
            onMute={page.switches.mute ? () => page.switches.mute?.(r, !r.muted) : undefined}
            onDelete={() => page.setAsking(r)}
          />
        }
      />
    ));
  return (
    <li className="flex min-w-[188px] flex-none list-none">
      {failed ? (
        <ReadFailed what="your routines" onRetry={onRetry} />
      ) : mine ? (
        <div className="routine-slot">
          <Icon name="repeat" size="l" className="text-ink-4" />
          <p className="m-0 text-body leading-[1.45] text-ink-2">
            {starts ? PAGE_WORDS.noneYet : PAGE_WORDS.noneYetAlone}
          </p>
        </div>
      ) : (
        <Skeleton rows={2} height={44} />
      )}
    </li>
  );
}

/** Every app Plugins shows as connected, a watched one by the parts of it Atlas reads. */
function useReadableApps() {
  const apps = useWatchedApps();
  const listed = useConnectors().data?.connectors ?? [];
  const local = useLocalConnectors();
  const custom = useCustomMcp().data?.connections ?? [];
  if (!apps) return null;
  const known = [...apps.reading, ...apps.unreachable];
  const on = [...listed, ...local]
    .filter((c) => c.status === "on" && c.local?.kind !== "route")
    // Its watched parts say it already ("Gmail, Calendar" for Google).
    .filter((c) => !known.some((part) => part === c.name || c.reads.includes(part)))
    .map((c) => c.name);
  return {
    ...apps,
    reading: [...new Set([...apps.reading, ...on, ...custom.map((c) => c.name)])],
  };
}

function ReadableApps() {
  const apps = useReadableApps();
  const navigator = useNavigator();
  if (!apps) return null;
  const none = apps.reading.length === 0 && apps.unreachable.length === 0;
  return (
    <CardGroup name={PAGE_WORDS.reads}>
      <li className="flex w-[264px] flex-none list-none flex-col items-start gap-3">
        <div className="flex max-h-[240px] flex-wrap items-center gap-1.5 overflow-y-auto">
          {apps.reading.map((app) => (
            <Tag key={app}>{app}</Tag>
          ))}
          {apps.unreachable.map((app) => (
            <Tag key={app} warn>
              Can't reach {app}
            </Tag>
          ))}
          {none && (
            <span className="text-meta text-ink-3">
              {apps.paused ? PAGE_WORDS.paused : PAGE_WORDS.noApps}
            </span>
          )}
        </div>
        <Button type="button" size="sm" onClick={() => navigator.go("connectors")}>
          {PAGE_WORDS.connectMore}
        </Button>
        {apps.outOfDate && <OutOfDateNote />}
      </li>
    </CardGroup>
  );
}

function Layers({ page, runsUnread }: { page: RoutinesPageMoves; runsUnread: boolean }) {
  const reviewOf = useRunReviews();
  const { open, setOpen, asking, setAsking, switches } = page;
  const close = () => setOpen(null);
  const runsOf = open?.what === "runs" ? page.rows?.find((r) => r.id === open.id) : undefined;
  const runsTrigger = runsOf?.schedule?.trigger ?? null;
  const history = useRoutineRuns(runsOf);
  return (
    <>
      {runsOf && (
        <RoutineRuns
          key={runsOf.id}
          r={runsOf}
          rows={runRows({ ...runsOf, runs: history.runs }, page.now, page.zone)}
          older={history}
          unread={runsUnread}
          next={page.next(runsOf)}
          onClose={close}
          onDraft={() => switches.set(runsOf, true)}
          onPause={() => switches.set(runsOf, false)}
          onMute={switches.mute ? () => switches.mute?.(runsOf, !runsOf.muted) : undefined}
          onRun={() => void page.runNow(runsOf)}
          onDryRun={!runsOf.builtIn ? () => void page.runNow(runsOf, { dryRun: true }) : undefined}
          onResetMemory={!runsOf.builtIn ? () => void page.resetMemory(runsOf) : undefined}
          onSaveInstruction={
            !runsOf.builtIn && runsTrigger
              ? (instruction) =>
                  page.save({
                    editing: {
                      id: runsOf.id,
                      ...(runsOf.editing?.revision !== undefined
                        ? { revision: runsOf.editing.revision }
                        : {}),
                      on: runsOf.on,
                      preserveMemory: true,
                    },
                    name: runsOf.name,
                    task: instruction,
                    description: runsOf.does,
                    trigger: runsTrigger,
                    endsAt: runsOf.schedule?.endsAt ?? null,
                    cadence: runsOf.cadence,
                  })
              : undefined
          }
          nothingToRun={page.nothingToRun(runsOf)}
          connectToRun={page.connectToRun(runsOf)}
          onEdit={() => page.compose({ edit: runsOf })}
          onDelete={() => setAsking(runsOf)}
          onStop={switches.stop ? () => switches.stop?.(runsOf) : undefined}
          reviewOf={reviewOf}
        />
      )}
      {open?.what === "new" && (
        <NewRoutineWithPreflight
          edit={open.composer.edit}
          start={open.composer.start}
          seed={open.composer.seed}
          suggestion={open.composer.suggestion}
          onSave={page.save}
          onClose={close}
        />
      )}
      {asking && (
        <ConfirmDelete
          r={asking}
          onKeep={() => setAsking(null)}
          onDelete={(stop) => {
            const mine = page.mine ?? [];
            const at = mine.findIndex((r) => r.id === asking.id);
            setAsking(null);
            close();
            switches.remove(asking, stop);
            focusOn((mine[at + 1] ?? mine[at - 1])?.id);
          }}
        />
      )}
    </>
  );
}

function NewRoutineWithPreflight(props: Parameters<typeof NewRoutine>[0]) {
  const engine = use(EngineContext);
  const navigator = useNavigator();
  return (
    <NewRoutine
      {...props}
      onOpenConnectors={() => navigator.go("connectors")}
      onCheckPreflight={
        engine
          ? (instruction) =>
              engine.request("routine.preflight", {
                instruction,
                declared_sources: [],
                local_mac_connected: true,
              })
          : undefined
      }
    />
  );
}

function Phrases({ say }: { say: readonly Sayable[] }) {
  const waiting = useSaid(say);
  return waiting.length > 0 ? <SayingBars waiting={waiting} /> : null;
}
