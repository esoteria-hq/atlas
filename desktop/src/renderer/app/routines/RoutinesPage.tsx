// Routines: the user's routines, what Atlas suggests, ideas from the templates and Atlas's own
// briefs.
import { use, useState } from "react";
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
import { useRepZone } from "../../api/settings";
import type { CardWorth } from "../../api/worth";
import { Icon } from "../../components/icon";
import { OutOfDateNote } from "../../components/out-of-date";
import { Page, ReadFailed, Section, Skeleton } from "../../components/page";
import { type Sayable, SayingBars, useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { useRovingList } from "../../components/use-roving-list";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import type { SetupSeed } from "../../store/routine-setup-drafts";
import { REVEALED } from "../shell/reveal-row";
import { useScreenMeta } from "../shell/screen-meta";
import { useWatchedApps } from "../trail";
import { AtlasOwn } from "./AtlasOwn";
import { CommerceSection } from "./CommerceSection";
import { MORNING_BRIEF, MorningBriefGroup } from "./MorningBrief";
import { NewRoutine } from "./NewRoutine";
import { Figures, RoutineRow } from "./RoutineCards";
import { ConfirmDelete, RoutineMenu, Tag } from "./RoutineRows";
import { RoutineRuns } from "./RoutineSheets";
import { Ideas, SayBox, ideasFrom } from "./RoutineStarts";
import { Suggested } from "./SuggestedRows";
import {
  PAGE_WORDS,
  lastRunWords,
  nextWhen,
  runRows,
  summarySaid,
  waitsOnShelf,
} from "./routine-words";
import { useRunReviews } from "./use-run-reviews";
import {
  useAnnounceAdded,
  useFixRoutine,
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
  } = useRovingList<HTMLDivElement>({ fromRest: true, inPageOrder: true });
  const pick = (t: RoutineTemplate) =>
    page.compose({ seed: { sentence: t.sentence, name: t.name, slot: `template:${t.id}` } });
  return (
    <Page
      title="Routines"
      measure="wide"
      about={
        settled && page.mine ? (
          <Summary page={page} worth={read.data?.worth ?? []} suggested={suggested.length} />
        ) : undefined
      }
    >
      {/* The say box holds the app map's "templates" anchor, so a link to templates
          (`#atlas/routines/templates`) opens the composer's Templates tab. */}
      <div
        data-ui-anchor="templates"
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
      <div
        ref={walkRef}
        onKeyDown={walkKeys}
        onFocus={walkFocus}
        className="flex flex-wrap items-start gap-8"
      >
        {settled ? (
          <>
            <div className="flex min-w-0 flex-[999_1_520px] flex-col gap-8">
              <Suggested
                list={suggested}
                moves={{
                  ...offers,
                  change: (suggestion) => page.compose({ suggestion }),
                }}
              />
              <Section
                label={PAGE_WORDS.yours}
                anchor="your-routines"
                count={mine?.length || undefined}
              >
                <YourRoutines
                  page={page}
                  failed={read.isError}
                  onRetry={() => void read.refetch()}
                />
              </Section>
              <CommerceSection />
              <Ideas
                ideas={ideasFrom(templates, page.rows ?? [])}
                all={templates.length}
                onPick={pick}
                onAll={() => setMenu(true)}
              />
            </div>
            <aside className="flex max-w-full min-w-0 flex-[1_1_300px] flex-col gap-5">
              {page.builtIns?.some((r) => r.id === MORNING_BRIEF) === false && (
                <MorningBriefGroup />
              )}
              <AtlasOwn
                rows={page.builtIns ?? []}
                zone={page.zone}
                lastOf={page.last}
                onSet={page.switches.set}
                onLatest={(r) => page.setOpen({ what: "runs", id: r.id })}
                onAhead={page.ahead}
                onConnect={page.connect}
              />
              <ReadableApps />
            </aside>
          </>
        ) : (
          <Skeleton rows={3} height={44} />
        )}
      </div>
      <Phrases say={examplePhrases(page)} />
      <Layers page={page} runsUnread={!!read.data?.runsUnread} />
    </Page>
  );
}

function useOnceTrue(now: boolean): boolean {
  const [held, setHeld] = useState(now);
  if (now && !held) setHeld(true);
  return held || now;
}

function Summary({
  page,
  worth,
  suggested,
}: {
  page: RoutinesPageMoves;
  worth: readonly CardWorth[];
  suggested: number;
}) {
  const mine = page.mine ?? [];
  const found = worth.filter((w) => w.usd > 0 || !!w.other);
  const fromMine = mine.some((r) => r.on && r.worth?.length);
  const lead = summarySaid({
    mine,
    ownOn: (page.builtIns ?? []).filter((r) => r.on).length,
    suggested,
    now: page.now,
    zone: page.zone,
  });
  const who = fromMine ? "they" : "Atlas's own";
  return (
    <p className="m-0">
      {lead}
      {found.length > 0 &&
        (mine.length ? (
          <span className="block">
            This month {who} put <Figures worth={found} /> in play
          </span>
        ) : (
          <>
            {" "}
            This month Atlas's own put <Figures worth={found} /> in play.
          </>
        ))}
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
  onRetry,
}: {
  page: RoutinesPageMoves;
  failed: boolean;
  onRetry: () => void;
}) {
  const { mine } = page;
  if (mine?.length)
    return (
      <ul className="m-0 list-none rounded-sheet bg-paper-2 p-0 shadow-(--shadow-card)">
        {mine.map((r) => (
          <RoutineRow
            key={r.id}
            r={r}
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
        ))}
      </ul>
    );
  if (failed) return <ReadFailed what="your routines" onRetry={onRetry} />;
  if (mine)
    return (
      <div className="flex items-center gap-3.5 rounded-sheet bg-paper p-sheet">
        <span className="grid size-[34px] flex-none place-items-center rounded-[10px] bg-paper-2 text-ink-2">
          <Icon name="repeat" size="s" />
        </span>
        <p className="m-0 flex-1 text-body text-ink-2">{PAGE_WORDS.noneYet}</p>
      </div>
    );
  return <Skeleton rows={2} height={44} />;
}

function ReadableApps() {
  const apps = useWatchedApps();
  const navigator = useNavigator();
  if (!apps) return null;
  const none = apps.reading.length === 0 && apps.unreachable.length === 0;
  return (
    <Section label={PAGE_WORDS.reads} className="px-1">
      <div className="flex flex-wrap items-center gap-1.5">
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
        <Button type="button" variant="ghost" size="sm" onClick={() => navigator.go("connectors")}>
          {PAGE_WORDS.connectMore}
        </Button>
      </div>
      {apps.outOfDate && <OutOfDateNote className="mt-1.5" />}
    </Section>
  );
}

function Layers({ page, runsUnread }: { page: RoutinesPageMoves; runsUnread: boolean }) {
  const reviewOf = useRunReviews();
  const { open, setOpen, asking, setAsking, switches } = page;
  const close = () => setOpen(null);
  const runsOf = open?.what === "runs" ? page.rows?.find((r) => r.id === open.id) : undefined;
  const history = useRoutineRuns(runsOf);
  const runsTrigger = runsOf?.schedule?.trigger ?? null;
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
            setAsking(null);
            close();
            switches.remove(asking, stop);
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
