// Shared saved routines, accepted creation and edits, direct lifecycle controls and execution links.
// Brand v5: a routine is said in one sentence (the Compose key or typed), not filled in; Atlas's
// suggestions come lit; every routine is a card with what it does, when, what it last made, the
// dollars its work put in play this month, and its switch; Atlas's built-in routines are one line,
// right under the month's total so the total adds up where it's read (round 8 sweep), the Morning
// brief's carrying its switch and time (`MorningBrief.tsx`); the week is
// a strip of when Atlas works, each run named and opening its routine.
import { Fragment, type ReactNode, useId, useState } from "react";
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import {
  type Routine,
  type RoutineSuggestion,
  ROUTINES_KEY,
  type RoutinesRead,
  useRoutines,
  useRoutineSuggestions,
} from "../../api/routines";
import { Page, ReadFailed, Section, Skeleton } from "../../components/page";
import { useRovingList } from "../../components/use-roving-list";
import { FoldRow, HomeRow, HomeRows } from "../home";
import { Watching } from "../trail";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { REVEALED } from "../shell/reveal-row";
import { useScreenMeta } from "../shell/screen-meta";
import {
  MORNING_BRIEF,
  MORNING_BRIEF_ROOM,
  MorningBriefGroup,
  MorningBriefKeys,
  useMorningBriefLine,
} from "./MorningBrief";
import { NewRoutine } from "./NewRoutine";
import { hasWeek, RoutineCard, SayRoutine, WeekStrip } from "./RoutineCards";
import { BookMark } from "../../components/book-mark";
import { figure, type Worth } from "../../api/worth";
import { type Sayable, SayingBars, useSaid } from "../../components/say";
import { type IconName } from "../../components/icon";
import { Switch } from "../../components/ui/switch";
import { ENDED_WORDS } from "../../api/routines";
import { variant } from "../../lib/variant";
import { cap } from "../../lib/words";
import { ConfirmDelete, RoutineMenu } from "./RoutineRows";
import { BuiltInsSheet, RoutineRuns, Suggestions } from "./RoutineSheets";
import { howOften, lastRunWords, nextWhen, runRows, waitsOn, waitsOnShelf } from "./routine-words";
import { useRunReviews } from "./use-run-reviews";
import {
  useAnnounceAdded,
  useRoutineSwitches,
  useFixRoutine,
  useRunNow,
  useSaveRoutine,
  useSuggestionMoves,
} from "./use-routine-changes";

const CLOCK_MS = 30_000;

/** What the New routine drawer opens on. */
type Composer = { edit?: Routine; start?: "say" | "templates" };
/** What is open over the page (Delete's question opens over a routine's runs, and Keep it goes
 * back to them). */
type Open =
  { what: "new"; composer: Composer } | { what: "manage" } | { what: "runs"; id: string } | null;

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
  // What every routine put in play this month, as the engine counts it: each deal once, however
  // many routines' drafts reached it, and routines switched off since included.
  const found = (read.data?.worth ?? []).filter((w) => w.usd > 0 || !!w.other);
  // Whether the rep's own routines put any of it in play: if none did, the line says it all came
  // from Atlas's own (round 8: "your routines... Atlas also runs" promised money that wasn't there).
  const fromMine = (mine ?? []).some((r) => r.on && r.worth?.length);
  const suggestionsRead = useRoutineSuggestions();
  const examples = examplePhrases(page, suggestionsRead.data ?? []);
  // R94: the page paints once. Everything under the say box waits for the read that carries the
  // user's routines (a list from Atlas in this window or the page copy, even one with none of the
  // user's own: ESO-484), and for the suggestions' read, then draws together; a failed read draws
  // with its error line. Until then the say box stands alone, and after 300 ms three skeleton rows
  // hold the first section's place.
  const settled = useOnceTrue(read.isError || !!read.data) && !suggestionsRead.isPending;
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true });
  // The week: folded behind a key at the page's foot (R49 a, the default), or the strip under the
  // say box (b, a taste set's other option, never in a packaged build).
  const weekShown = !!page.rows && hasWeek(page.rows, page.now);
  const weekFolds = variant("routines-week") === "a";
  const strip = (bare: boolean) =>
    page.rows && (
      <WeekStrip
        rows={page.rows}
        now={page.now}
        bare={bare}
        onOpen={(id) => page.setOpen({ what: "runs", id })}
      />
    );
  // Templates are the composer's Templates tab (R49): one way to them, never a header key beside
  // the say box. The say box holds the app map's "templates" anchor, so a link to templates
  // (`#atlas/routines/templates`) opens the composer there, as Connectors' Connected tab does.
  return (
    <Page title="Routines" measure="read">
      {settled && found.length > 0 && (
        <p className="m-0 -mt-4 text-row leading-[1.55] text-ink-2">
          This month routines put <Figures worth={found} /> in play
          {!fromMine && " from the ones Atlas runs on its own"}.
        </p>
      )}
      {/* The say box is the page's one invitation, and with no routine of the user's its empty
          state (REDESIGN-R5 09). */}
      <div
        data-ui-anchor="templates"
        ref={(row) => {
          if (!row) return;
          const open = () => page.compose({ start: "templates" });
          row.addEventListener(REVEALED, open);
          return () => row.removeEventListener(REVEALED, open);
        }}
      >
        <SayRoutine onSay={() => page.compose({ start: "say" })} />
      </div>
      {settled && weekShown && !weekFolds && strip(false)}
      {/* One list the arrows walk: the suggestions' rows, the user's routines, Atlas's own. */}
      <div ref={walkRef} onKeyDown={walkKeys} onFocus={walkFocus} className="contents">
        {settled ? (
          <>
            {page.builtIns?.some((r) => r.id === MORNING_BRIEF) === false && <MorningBriefGroup />}
            <Suggested />
            {(page.mine === null || page.mine.length > 0) && (
              <Section label="Your routines" anchor="your-routines">
                <YourRoutines
                  page={page}
                  failed={read.isError}
                  onRetry={() => void read.refetch()}
                />
              </Section>
            )}
            <AtlasOwn page={page} />
            {weekShown && weekFolds && <WeekFold>{strip(true)}</WeekFold>}
          </>
        ) : (
          <Skeleton rows={3} height={44} />
        )}
      </div>
      {/* What the user can say of their own routines stays said, never printed: the say box is the
          page's one invitation (R49). A said change counts down its Undo here. */}
      <Phrases say={page.mine?.length ? examples : []} />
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

/** Atlas's own routines at the page's foot (REDESIGN-R5 09): a flat row each, opening its runs
 * (or, waiting on a tool, where its Connect is), its dollar at the right end, Off when it is off.
 * "Turn off the <name>", said, stops one that is on after its Undo, which counts down in the
 * rows' place, and "Turn on the <name>" starts one that is off the same way. Under them, what
 * Atlas watches (moved from What Atlas did's header). */
function AtlasOwn({ page }: { page: RoutinesPageMoves }) {
  const builtIns = page.builtIns ?? [];
  const briefLine = useMorningBriefLine();
  const waiting = useSaid(
    builtIns.map((r) => {
      const turn = r.on ? "off" : "on";
      return {
        words: `Turn ${turn} the ${r.name.toLowerCase()}`,
        run: () => page.switches.set(r, !r.on),
        effect: "changes" as const,
        doing: `Turning ${turn} the ${r.name.toLowerCase()}`,
      };
    }),
  );
  // With none of its own to list, what Atlas watches still closes the page.
  if (builtIns.length === 0) return <Watching appsOnly className="text-faint text-ink-3" />;
  return (
    <Section label="Atlas's own" anchor="atlas-own">
      {waiting.length > 0 ? (
        <SayingBars waiting={waiting} />
      ) : (
        <HomeRows>
          {builtIns.map((r) => (
            <HomeRow
              key={r.id}
              icon={ownIcon(r)}
              title={<span className={r.on ? undefined : "text-ink-3"}>{r.name}</span>}
              end={
                !r.on ? (
                  <span>Off</span>
                ) : r.worth?.length ? (
                  <span className="text-ink">
                    <Figures worth={r.worth} />
                  </span>
                ) : undefined
              }
              label={r.name}
              description={r.on ? undefined : "Off"}
              // The morning brief's switch and time stand on its own row, and what keeps it
              // from running or changing is said under its name.
              {...(r.id === MORNING_BRIEF
                ? {
                    line: briefLine,
                    description:
                      [r.on ? undefined : "Off", briefLine].filter(Boolean).join(". ") || undefined,
                    after: <MorningBriefKeys />,
                    afterRoom: MORNING_BRIEF_ROOM,
                    data: { "data-ui-anchor": "morning-brief" },
                  }
                : {})}
              onOpen={() =>
                // One waiting on a tool opens where its Connect is; else its runs.
                r.hasRuns && !waitsOn(r)
                  ? page.setOpen({ what: "runs", id: r.id })
                  : page.setOpen({ what: "manage" })
              }
            />
          ))}
        </HomeRows>
      )}
      <Watching appsOnly className="text-faint text-ink-3" />
    </Section>
  );
}

/** The page's rows as shown (with changes on their way), what is open over it, and its moves. */
function useRoutinesPage(data: RoutinesRead | undefined, readAfterMount: boolean) {
  const now = new Date(useNow(CLOCK_MS));
  const switches = useRoutineSwitches();
  const rows = data ? switches.shown(data.routines) : null;
  const mine = rows?.filter((r) => !r.builtIn) ?? null;
  const [open, setOpen] = useState<Open>(null);
  const [asking, setAsking] = useState<Routine | null>(null);
  const [fresh, setFresh] = useAnnounceAdded(mine, switches.unadd, readAfterMount);
  const runs = useRunNow();
  const fix = useFixRoutine();
  const navigator = useNavigator();
  return {
    fix: (r: Routine, answer?: string) =>
      r.stuck?.fix === "connect"
        ? navigator.go("connectors", { id: r.stuck.connector ?? undefined })
        : void fix(r, answer),
    now,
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
    last: (r: Routine) => lastRunWords(r, now),
    next: (r: Routine) => (r.next ? nextWhen(r.next, now) : null),
    compose: (composer: Composer = {}) => setOpen({ what: "new", composer }),
  };
}

type RoutinesPageMoves = ReturnType<typeof useRoutinesPage>;

/** What the rep can say here, naming their own routines: switching one (an off one on, else an
 * on one off) and running one; with none of their own, a routine said in a sentence instead. Each
 * is also a click. */
function examplePhrases(
  page: RoutinesPageMoves,
  suggested: readonly RoutineSuggestion[],
): Sayable[] {
  const mine = page.mine ?? [];
  const switched = mine.find((r) => !r.on) ?? mine[0];
  if (!switched) {
    // With none of the rep's own, the example is the routine Atlas suggests from their work
    // (.scratch/atlas-suggestions/spec.md), and none when it suggests none.
    const first = suggested.find((s) => !s.turnsOn);
    return first
      ? [
          {
            words: `${first.cadence.charAt(0).toUpperCase()}${first.cadence.slice(1)}, ${first.what}`,
            run: () => page.compose({ start: "say" }),
            example: true,
          },
        ]
      : [];
  }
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

/** Suggested by Atlas, above the list, when it suggests anything: rows, no explainer. */
function Suggested() {
  const suggestions = useRoutineSuggestions().data ?? [];
  const offers = useSuggestionMoves();
  if (suggestions.length === 0) return null;
  return (
    <Section anchor="suggested" label="Suggested by Atlas">
      <Suggestions
        list={suggestions}
        busy={offers.busy}
        onAdd={offers.add}
        onDismiss={offers.dismiss}
      />
    </Section>
  );
}

/** The rep's routines as cards; none yet; can't be read; or still being read. */
function YourRoutines({
  page,
  failed,
  onRetry,
}: {
  page: RoutinesPageMoves;
  failed: boolean;
  onRetry: () => void;
}) {
  const { mine, setOpen } = page;
  if (mine?.length) {
    return (
      <HomeRows>
        {mine.map((r) => {
          const menu = (
            <RoutineMenu
              r={r}
              onEdit={() => page.compose({ edit: r })}
              onRun={() => void page.runNow(r)}
              onDelete={() => page.setAsking(r)}
            />
          );
          const open = () => setOpen({ what: "runs", id: r.id });
          // A stuck routine is not a quiet row: its card, raised, with its fix (R49).
          if (r.on && r.stuck)
            return (
              <li key={r.id} className="my-5">
                <RoutineCard
                  r={r}
                  raised
                  last={page.last(r)}
                  next={page.next(r)}
                  fresh={page.fresh === r.id}
                  onOpen={open}
                  onSet={(on) => page.switches.set(r, on)}
                  onFix={(answer) => page.fix(r, answer)}
                  menu={menu}
                />
              </li>
            );
          const last = page.last(r);
          const next = page.next(r);
          const ended = r.on ? null : r.ended ? ENDED_WORDS[r.ended].word : "off";
          return (
            <HomeRow
              key={r.id}
              icon={ownIcon(r)}
              className={page.fresh === r.id ? "animate-flash" : undefined}
              title={<span className={r.on ? undefined : "text-ink-3"}>{r.name}</span>}
              line={r.running ? <span className="working">Running now</span> : undefined}
              end={
                <>
                  <span className="text-faint text-ink-3">{howOften(r)}</span>
                  {ended && <span className="text-faint text-ink-3">{ended}</span>}
                  {r.on && r.worth?.length ? (
                    <span className="text-ink">
                      <Figures worth={r.worth} />
                    </span>
                  ) : null}
                </>
              }
              label={r.name}
              // What ran and that it found nothing are said, not drawn: a routine that ran clean
              // has nothing to say (R49).
              description={[
                r.does,
                howOften(r),
                ended,
                r.on
                  ? null
                  : r.ended
                    ? ENDED_WORDS[r.ended].line
                    : "Off: reads nothing until you switch it on",
                r.on && next ? `next ${next}` : null,
                r.on && last ? cap(last) : null,
                r.on && !last ? "Hasn't run yet" : null,
              ]
                .filter(Boolean)
                .join(", ")}
              onOpen={open}
              after={
                <>
                  <Switch on={r.on} onFlip={() => page.switches.set(r, !r.on)} label={r.name} />
                  {menu}
                </>
              }
            />
          );
        })}
      </HomeRows>
    );
  }
  if (failed) {
    return <ReadFailed what="your routines" onRetry={onRetry} />;
  }
  return <RowsLoading />;
}

/** What opens over the page: Manage, a routine's runs, New routine or Edit, and Delete's question. */
function Layers({ page, runsUnread }: { page: RoutinesPageMoves; runsUnread: boolean }) {
  const navigator = useNavigator();
  const reviewOf = useRunReviews();
  const { open, setOpen, asking, setAsking, switches } = page;
  const close = () => setOpen(null);
  // Any routine's runs open here: the rep's own and Atlas's built-in ones alike.
  const runsOf = open?.what === "runs" ? page.rows?.find((r) => r.id === open.id) : undefined;
  return (
    <>
      {open?.what === "manage" && page.builtIns && (
        <BuiltInsSheet
          rows={page.builtIns}
          lastOf={page.last}
          onSet={switches.set}
          onConnect={(r) => {
            const shelf = waitsOnShelf(r);
            navigator.go("connectors", shelf ? { tab: shelf } : undefined);
          }}
          onClose={close}
        />
      )}
      {runsOf && (
        <RoutineRuns
          key={runsOf.id}
          r={runsOf}
          rows={runRows(runsOf, page.now)}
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

/** The rows before Atlas answers: the same shape, no switch stating anything. */
function RowsLoading() {
  // Two rows at their height, R29's one look: 44 px rows with no outline (R49).
  return <Skeleton rows={2} height={44} />;
}

/** Each figure as its book's dot then the figure, one per book and currency, in money's weight. */
function Figures({ worth }: { worth: readonly Worth[] }) {
  return (
    <span>
      {worth.map((w, i) => (
        <Fragment key={`${w.book} ${w.other?.currency ?? "USD"} ${i}`}>
          {/* Read as a list, as money is on every page (R90): "a and b", "a, b, and c". */}
          {i > 0 && (worth.length === 2 ? " and " : i === worth.length - 1 ? ", and " : ", ")}
          {/* What makes it up names itself on hover. */}
          <span
            title={w.basis || undefined}
            className="inline-flex items-center gap-1 font-bold text-ink tabular-nums"
          >
            <BookMark book={w.book} />
            {figure(w)}
          </span>
        </Fragment>
      ))}
    </span>
  );
}

/** A routine's own mark, when it has one: the repeat mark every routine would wear says nothing
 * (R49). */
const ownIcon = (r: Routine): IconName | undefined =>
  r.icon && r.icon !== "repeat" ? r.icon : undefined;

/** The phrases a page keeps said without printing them; a said change counts down here. */
function Phrases({ say }: { say: readonly Sayable[] }) {
  const waiting = useSaid(say);
  return waiting.length > 0 ? <SayingBars waiting={waiting} /> : null;
}

/** The week behind a fold row at the page's foot (R99), closed at rest; opened, the strip in
 * place. */
function WeekFold({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <section aria-label="This week" className="flex flex-col gap-3">
      <HomeRows>
        <FoldRow
          words="This week"
          expanded={open}
          controls={id}
          indent={false}
          onOpen={() => setOpen(!open)}
        />
      </HomeRows>
      <div id={id} hidden={!open}>
        {children}
      </div>
    </section>
  );
}
