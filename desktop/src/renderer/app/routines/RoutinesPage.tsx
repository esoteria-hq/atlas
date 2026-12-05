// Routines: shared saved routines, creation and edits, direct lifecycle controls and execution
// links.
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

type Composer = { edit?: Routine; start?: "say" | "templates" };
type Open =
  { what: "new"; composer: Composer } | { what: "manage" } | { what: "runs"; id: string } | null;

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
  if (linked && openedFor !== linked.id) {
    setOpenedFor(linked.id);
    page.compose({ edit: linked });
  }
  const found = (read.data?.worth ?? []).filter((w) => w.usd > 0 || !!w.other);
  const fromMine = (mine ?? []).some((r) => r.on && r.worth?.length);
  const suggestionsRead = useRoutineSuggestions();
  const examples = examplePhrases(page, suggestionsRead.data ?? []);
  const settled = useOnceTrue(read.isError || !!read.data) && !suggestionsRead.isPending;
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true });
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
  return (
    <Page title="Routines" measure="read">
      {settled && found.length > 0 && (
        <p className="m-0 -mt-4 text-row leading-[1.55] text-ink-2">
          This month routines put <Figures worth={found} /> in play
          {!fromMine && " from the ones Atlas runs on its own"}.
        </p>
      )}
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
      <Phrases say={page.mine?.length ? examples : []} />
      <Layers page={page} runsUnread={!!read.data?.runsUnread} />
    </Page>
  );
}

function useOnceTrue(now: boolean): boolean {
  const [held, setHeld] = useState(now);
  if (now && !held) setHeld(true);
  return held || now;
}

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

function examplePhrases(
  page: RoutinesPageMoves,
  suggested: readonly RoutineSuggestion[],
): Sayable[] {
  const mine = page.mine ?? [];
  const switched = mine.find((r) => !r.on) ?? mine[0];
  if (!switched) {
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

function Layers({ page, runsUnread }: { page: RoutinesPageMoves; runsUnread: boolean }) {
  const navigator = useNavigator();
  const reviewOf = useRunReviews();
  const { open, setOpen, asking, setAsking, switches } = page;
  const close = () => setOpen(null);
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

function RowsLoading() {
  return <Skeleton rows={2} height={44} />;
}

function Figures({ worth }: { worth: readonly Worth[] }) {
  return (
    <span>
      {worth.map((w, i) => (
        <Fragment key={`${w.book} ${w.other?.currency ?? "USD"} ${i}`}>
          {i > 0 && (worth.length === 2 ? " and " : i === worth.length - 1 ? ", and " : ", ")}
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

const ownIcon = (r: Routine): IconName | undefined =>
  r.icon && r.icon !== "repeat" ? r.icon : undefined;

function Phrases({ say }: { say: readonly Sayable[] }) {
  const waiting = useSaid(say);
  return waiting.length > 0 ? <SayingBars waiting={waiting} /> : null;
}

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
