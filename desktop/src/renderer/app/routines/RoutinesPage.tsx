// Routines (the approved design, 2026-12-06): one page in two columns, useful before the user has a
// routine of their own. A line says how many of theirs run, what runs next and what the month put
// in play; a box takes a routine in a sentence, with the templates behind its + key and four under
// it. The main column holds what Atlas suggests from the user's own work, their routines as rows,
// and ideas from the templates; the side column, which wraps under on a narrow window, holds
// Atlas's own briefs, what comes up in the next seven days and what routines can read. One list the
// arrows walk runs through both columns, the main one to its end and then the side one, as it does
// when the side column wraps under. A routine said in words opens New routine on them.
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import {
  type Routine,
  type RoutineSuggestion,
  type RoutineTemplate,
  ROUTINES_KEY,
  type RoutinesRead,
  useRoutines,
  useRoutineSuggestions,
  useRoutineTemplates,
  useRoutinesZone,
  useUpcoming,
} from "../../api/routines";
import type { Worth } from "../../api/worth";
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
import { ComingUp } from "./ComingUp";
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
  useRoutineSwitches,
  useRunNow,
  useSaveRoutine,
  useSuggestionMoves,
} from "./use-routine-changes";

const CLOCK_MS = 30_000;

/** What the New routine drawer opens on: a routine to edit, its Templates tab, words, or a
 * suggestion to change before it is added. */
type Composer = {
  edit?: Routine;
  start?: "say" | "templates";
  seed?: SetupSeed;
  suggestion?: RoutineSuggestion;
};
/** What is open over the page (Delete's question opens over a routine's runs, and Keep it goes
 * back to them). */
type Open = { what: "new"; composer: Composer } | { what: "runs"; id: string } | null;

export function RoutinesPage() {
  useScreenMeta({ crumbs: [["Routines"]] });
  const read = useRoutines();
  // R57: the list "Added" is judged against is one Atlas sent in this window: a page copy restored
  // from this computer is invalidated as it is restored, and never the baseline.
  const queries = useQueryClient();
  const fromEngine =
    !!read.data && read.isSuccess && queries.getQueryState(ROUTINES_KEY)?.isInvalidated === false;
  const page = useRoutinesPage(read.data, fromEngine);
  const { mine } = page;
  const nav = useStore(useNavigator().$nav);
  // A link to a routine's editor opens it as the page draws, once for each routine it names.
  const [openedFor, setOpenedFor] = useState<string | null>(null);
  const linked = nav.tab === "edit" ? mine?.find((item) => item.id === nav.id) : undefined;
  if (linked && openedFor !== linked.id) {
    setOpenedFor(linked.id);
    page.compose({ edit: linked });
  }
  const suggestionsRead = useRoutineSuggestions();
  const suggested = suggestionsRead.data ?? [];
  const templates = useRoutineTemplates().data ?? [];
  const upcoming = useUpcoming();
  const offers = useSuggestionMoves();
  const [menu, setMenu] = useState(false);
  // R94: the page paints once. Everything under the say box waits for the read that carries the
  // user's routines (a list from Atlas in this window or the page copy, even one with none of the
  // user's own: ESO-484), and for the suggestions' read, then draws together; a failed read draws
  // with its error line. Until then the say box stands alone, and after 300 ms skeleton rows hold
  // the columns' place.
  const settled = useOnceTrue(read.isError || !!read.data) && !suggestionsRead.isPending;
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true, inPageOrder: true });
  const pick = (t: RoutineTemplate) =>
    page.compose({ seed: { sentence: t.sentence, name: t.name, slot: `template:${t.id}` } });
  return (
    <Page title="Routines" measure="wide">
      {settled && page.mine && (
        <Summary
          page={page}
          worth={read.data?.worth ?? []}
          suggested={suggested.length}
          next={upcoming.data === undefined ? undefined : (upcoming.data?.next ?? null)}
        />
      )}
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
                right={
                  mine?.length ? (
                    <span className="text-meta text-ink-3">{mine.length}</span>
                  ) : undefined
                }
              >
                <YourRoutines
                  page={page}
                  failed={read.isError}
                  onRetry={() => void read.refetch()}
                />
              </Section>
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
                lastOf={page.last}
                onSet={page.switches.set}
                onLatest={(r) => page.setOpen({ what: "runs", id: r.id })}
                onConnect={page.connect}
              />
              <ComingUp upcoming={upcoming.data} failed={upcoming.isError} now={page.now} />
              <ReadableApps />
            </aside>
          </>
        ) : (
          <Skeleton rows={3} height={44} />
        )}
      </div>
      {/* What the user can say of their own routines stays said, never printed: the say box is the
          page's one invitation (R49). A said change counts down its Undo here. */}
      <Phrases say={examplePhrases(page)} />
      <Layers page={page} runsUnread={!!read.data?.runsUnread} />
    </Page>
  );
}

/** True from the first render it is true on, and from then on (a later refetch never takes the
 * page back to its skeleton). */
function useOnceTrue(now: boolean): boolean {
  const [held, setHeld] = useState(now);
  if (now && !held) setHeld(true);
  return held || now;
}

/** The page's first line: its routines and what runs next, then what every routine put in play
 * this month as the engine counts it (each deal once, routines switched off since included), said
 * as coming from Atlas's own when none of the user's routines put any of it in play (round 8). */
function Summary({
  page,
  worth,
  suggested,
  next,
}: {
  page: RoutinesPageMoves;
  worth: readonly Worth[];
  suggested: number;
  /** The first of the user's runs Atlas lists to come; undefined until that list is read. */
  next: { name: string; at: string } | null | undefined;
}) {
  const mine = page.mine ?? [];
  const found = worth.filter((w) => w.usd > 0 || !!w.other);
  const fromMine = mine.some((r) => r.on && r.worth?.length);
  const lead = summarySaid({
    mine,
    ownOn: (page.builtIns ?? []).filter((r) => r.on).length,
    suggested,
    next,
    now: page.now,
    zone: page.zone,
  });
  const who = fromMine ? "they" : "Atlas's own";
  return (
    <p className="m-0 -mt-4 text-row leading-[1.55] text-ink-2">
      {lead}
      {found.length > 0 &&
        (mine.length ? (
          <>
            {" "}
            · this month {who} put <Figures worth={found} /> in play
          </>
        ) : (
          <>
            {" "}
            This month Atlas's own put <Figures worth={found} /> in play.
          </>
        ))}
    </p>
  );
}

/** The page's rows as shown (with changes on their way), what is open over it, and its moves. */
function useRoutinesPage(data: RoutinesRead | undefined, readAfterMount: boolean) {
  const now = new Date(useNow(CLOCK_MS));
  const zone = useRoutinesZone();
  const switches = useRoutineSwitches();
  const rows = data ? switches.shown(data.routines) : null;
  const mine = rows?.filter((r) => !r.builtIn) ?? null;
  const [open, setOpen] = useState<Open>(null);
  const [asking, setAsking] = useState<Routine | null>(null);
  const [fresh, setFresh] = useAnnounceAdded(mine, switches.unadd, readAfterMount, zone);
  const runs = useRunNow();
  const fix = useFixRoutine();
  const navigator = useNavigator();
  return {
    fix: (r: Routine, answer?: string) =>
      r.stuck?.fix === "connect"
        ? navigator.go("connectors", { id: r.stuck.connector ?? undefined })
        : void fix(r, answer),
    /** Connectors, on the shelf of the tool a built-in waits on. */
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
    asking,
    setAsking,
    fresh,
    setFresh,
    runNow: runs.run,
    nothingToRun: runs.nothing,
    connectToRun: runs.connect,
    save: useSaveRoutine(setFresh),
    last: (r: Routine) => lastRunWords(r, now, zone),
    next: (r: Routine) => (r.next ? nextWhen(r.next, now, zone) : null),
    compose: (composer: Composer = {}) => setOpen({ what: "new", composer }),
  };
}

type RoutinesPageMoves = ReturnType<typeof useRoutinesPage>;

/** What the user can say here, naming their own routines: switching one (an off one on, else an
 * on one off) and running one. Each is also a click. */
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

/** The user's routines as rows; none yet; can't be read; or still being read. */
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
            last={page.last(r)}
            next={page.next(r)}
            fresh={page.fresh === r.id}
            onOpen={() => page.setOpen({ what: "runs", id: r.id })}
            onSet={(on) => page.switches.set(r, on)}
            onFix={(answer) => page.fix(r, answer)}
            onRun={() => void page.runNow(r)}
            menu={
              <RoutineMenu
                r={r}
                onEdit={() => page.compose({ edit: r })}
                onRun={() => void page.runNow(r)}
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
  // Two rows at their height, R29's one look: 44 px rows with no outline (R49).
  return <Skeleton rows={2} height={44} />;
}

/** The apps routines can read, and the way to connect more. */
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

/** What opens over the page: a routine's runs, New routine or Edit, and Delete's question. */
function Layers({ page, runsUnread }: { page: RoutinesPageMoves; runsUnread: boolean }) {
  const reviewOf = useRunReviews();
  const { open, setOpen, asking, setAsking, switches } = page;
  const close = () => setOpen(null);
  // Any routine's runs open here: the user's own and Atlas's built-in ones alike.
  const runsOf = open?.what === "runs" ? page.rows?.find((r) => r.id === open.id) : undefined;
  return (
    <>
      {runsOf && (
        <RoutineRuns
          key={runsOf.id}
          r={runsOf}
          rows={runRows(runsOf, page.now, page.zone)}
          unread={runsUnread}
          next={page.next(runsOf)}
          onClose={close}
          onDraft={() => switches.set(runsOf, true)}
          onPause={() => switches.set(runsOf, false)}
          onRun={() => void page.runNow(runsOf)}
          nothingToRun={page.nothingToRun(runsOf)}
          connectToRun={page.connectToRun(runsOf)}
          onEdit={() => page.compose({ edit: runsOf })}
          onDelete={() => setAsking(runsOf)}
          onStop={switches.stop ? () => switches.stop?.(runsOf) : undefined}
          reviewOf={reviewOf}
        />
      )}
      {open?.what === "new" && (
        <NewRoutine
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
          onDelete={() => {
            setAsking(null);
            close();
            switches.remove(asking);
          }}
        />
      )}
    </>
  );
}

/** The phrases a page keeps said without printing them; a said change counts down here. */
function Phrases({ say }: { say: readonly Sayable[] }) {
  const waiting = useSaid(say);
  return waiting.length > 0 ? <SayingBars waiting={waiting} /> : null;
}
