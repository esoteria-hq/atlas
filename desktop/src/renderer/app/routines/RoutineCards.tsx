// Routines, rethought (brand v5, Akash 2026-10-10: "Don't just mimic the previous variant"). A
// routine is said, not filled in: the page opens on a box that takes one sentence ("every Friday
// at 5, recap my pipeline"), spoken with the Compose key or typed. The week is a strip, so when
// Atlas works is seen, not read. Every routine, the rep's own and Atlas's built-in ones alike, is a
// card (the approved design, .scratch/verification-2026-11-03/issues/73-routine-cards-in-the-users-
// words.md): its name, how often and when next, its switch and ⋯, what it does in the user's words
// (two lines at most; never the instruction Atlas keeps for its runs), what its drafts put in play
// this month (a dot and a dollar, or nothing for work with no dollar), and one last-run line.
import { ComposeKeycaps } from "../../components/say";
import { useComposeKey } from "../../lib/compose-key";
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { createScreen, type Screen } from "../../store/screen";
import { createSidePane } from "../../store/side-pane";
import { ScreenPane } from "../screen";
import "../screen/screen.css";
import { ENDED_WORDS, type Routine } from "../../api/routines";
import { figure } from "../../api/worth";
import { BOOK, BookMark } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { SectionLabel } from "../../components/page";
import { Orb } from "../../components/orb/Orb";
import { Switch } from "../../components/ui/switch";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useSomethingLit } from "../../store/lit-card";
import { cap } from "../../lib/words";
import { howOften } from "./routine-words";

/** One sentence makes a routine: the box opens New routine on its words. */
export function SayRoutine({ onSay }: { onSay: () => void }) {
  const composeKey = useComposeKey();
  // While a suggestion is open and lit, its words are the page's one invitation (R122, W10).
  const quiet = useSomethingLit();
  return (
    <button
      data-raw="tile"
      type="button"
      onClick={onSay}
      className="group flex min-h-[64px] w-full items-center gap-3.5 rounded-[16px] bg-paper-2 px-4 text-left shadow-(--shadow-ask) transition-shadow duration-200 hover:shadow-(--shadow-ask-lit)"
    >
      <Orb size={30} />
      {/* One line: its example is the field's placeholder once it opens (REDESIGN-R5 09). */}
      <span className="min-w-0 flex-1 truncate text-row leading-[1.55] text-ink">
        Say a routine and Atlas sets it up
      </span>
      <span
        aria-hidden={quiet || undefined}
        className={cn(
          "flex flex-none items-center gap-1 text-faint text-ink-3",
          quiet && "invisible",
        )}
      >
        <span className="mr-1 max-[640px]:hidden">{composeKey.how}</span>
        <ComposeKeycaps />
        <span className="mx-1.5 max-[640px]:hidden">and say it</span>
      </span>
    </button>
  );
}

interface Mark {
  id: string;
  /** The routine it belongs to. */
  routine: string;
  name: string;
  at: Date;
  /** Already ran (ink dot) or still to come (outlined). */
  done: boolean;
}

const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

/** The weekdays a routine's cadence names ("every weekday at 7 am", "every morning", "every
 * Friday at 4 pm"), or null when its words name no days (every 10 min, after meetings). */
function daysOf(cadence: string): Set<number> | null {
  const words = cadence.toLowerCase();
  if (/\bevery (weekday|workday|business day)/.test(words)) return new Set([1, 2, 3, 4, 5]);
  if (/\bevery (day|morning|evening|night)\b/.test(words)) return new Set([0, 1, 2, 3, 4, 5, 6]);
  const named = WEEKDAYS.flatMap((day, i) => (words.includes(day) ? [i] : []));
  return named.length ? new Set(named) : null;
}

/** The same time on the next day. */
function dayAfter(d: Date): Date {
  const next = new Date(d);
  next.setDate(next.getDate() + 1);
  return next;
}

/** This week as a strip, Monday to Sunday: each run that happened (quiet, "ran") and each one to
 * come, named by its routine with its time, and a press opens that routine (round 8 sweep: the
 * chips named nothing and did nothing). Only what the routines say: their runs and next run. */
/** Whether this week holds any run of the routines to show in the strip (R14's rule): the strip,
 * and its fold's key, are drawn only then. */
export const hasWeek = (rows: readonly Routine[], now: Date) => weekOf(rows, now).marks.length > 0;

function weekOf(rows: readonly Routine[], now: Date) {
  const monday = new Date(now);
  monday.setHours(0, 0, 0, 0);
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  const end = new Date(monday);
  end.setDate(end.getDate() + 7);
  const inWeek = (d: Date) => d >= monday && d < end;
  const marks: Mark[] = [];
  for (const r of rows.filter((r) => r.on)) {
    for (const run of r.runs.slice(0, 3)) {
      const at = new Date(run.at);
      if (inWeek(at) && run.status === "ran")
        marks.push({ id: `${r.id}-${run.at}`, routine: r.id, name: r.name, at, done: true });
    }
    if (r.next) {
      const at = new Date(r.next);
      if (inWeek(at))
        marks.push({ id: `${r.id}-next`, routine: r.id, name: r.name, at, done: false });
      // The rest of the week as its own schedule says (round 8: a daily routine shown on one day
      // read as "it won't run"); only days its words name, at its next run's time.
      const days = daysOf(r.cadence);
      if (days) {
        for (let d = dayAfter(at); inWeek(d); d = dayAfter(d)) {
          if (days.has(d.getDay()))
            marks.push({
              id: `${r.id}-${d.toDateString()}`,
              routine: r.id,
              name: r.name,
              at: d,
              done: false,
            });
        }
      }
    }
  }
  // A week with no run in it says nothing a user needs (REDESIGN-R5 09): not drawn.
  return { monday, marks };
}

export function WeekStrip({
  rows,
  now,
  onOpen,
  bare = false,
}: {
  rows: readonly Routine[];
  now: Date;
  onOpen: (id: string) => void;
  /** The strip alone, without its own label: a fold's key names it (R49). */
  bare?: boolean;
}) {
  const { monday, marks } = weekOf(rows, now);
  if (marks.length === 0) return null;
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(monday);
    d.setDate(d.getDate() + i);
    return d;
  });
  const clock = (d: Date) =>
    `${d.getHours() % 12 || 12}${d.getMinutes() ? `:${String(d.getMinutes()).padStart(2, "0")}` : ""} ${d.getHours() < 12 ? "am" : "pm"}`;
  // A day's runs of one routine: two say both times ("6 am and 12:56 pm"; live 2026-10-22 a Run it
  // now read "6 am ×2"), more the first and how many.
  const times = (m: { at: Date; ats: readonly Date[] }) =>
    m.ats.length <= 2 ? m.ats.map(clock).join(" and ") : `${clock(m.at)} ×${m.ats.length}`;
  const strip = (
    <ol className="m-0 grid list-none grid-cols-7 overflow-hidden rounded-[14px] p-0 shadow-(--shadow-line) max-[760px]:grid-cols-1">
      {days.map((d) => {
        const today = d.toDateString() === now.toDateString();
        // One line per routine per day: its times when it ran twice, else its first and how many
        // runs (Inbox replies runs every ten minutes; a strip of them would bury the rest).
        const sameDay = marks
          .filter((m) => m.at.toDateString() === d.toDateString())
          .sort((a, b) => a.at.getTime() - b.at.getTime());
        const here = sameDay
          .filter((m, i) => sameDay.findIndex((o) => o.name === m.name && o.done === m.done) === i)
          .map((m) => ({
            ...m,
            ats: sameDay.filter((o) => o.name === m.name && o.done === m.done).map((o) => o.at),
          }));
        return (
          <li
            key={d.toISOString()}
            className={cn(
              "flex min-h-[72px] flex-col gap-1.5 border-l border-hair-2 p-2.5 first:border-l-0 max-[760px]:min-h-0 max-[760px]:border-t max-[760px]:border-l-0",
              today && "bg-paper/70",
            )}
          >
            <span className={cn("text-meta", today ? "font-medium text-ink" : "text-ink-3")}>
              {d.toLocaleDateString("en-US", { weekday: "short" })} {d.getDate()}
              {today && <span className="ml-1.5 font-normal text-ink-3">today</span>}
            </span>
            {/* A key per routine that day, its name and time; what already ran is quieter. */}
            <span className="flex min-w-0 flex-col gap-1">
              {here.map((m) => (
                <button
                  data-raw="row"
                  key={m.id}
                  type="button"
                  onClick={() => onOpen(m.routine)}
                  aria-label={`${m.name}, ${times(m)}${m.done ? "" : ", next"}`}
                  className={cn(
                    "flex min-w-0 flex-col rounded-[6px] px-1.5 py-1 text-left text-[11px] leading-tight tabular-nums transition-colors hover:bg-paper",
                    m.done ? "text-ink-2" : "text-ink",
                  )}
                >
                  {/* Its name on a line of its own, so it reads whole; dot and time under it. */}
                  <span className="truncate">{m.name}</span>
                  {/* Ran: quiet; still to come: full ink (no dots, round 9). */}
                  <span className={m.done ? "text-ink-3" : "text-ink-3"}>
                    {m.done ? "ran " : ""}
                    {times(m)}
                  </span>
                </button>
              ))}
            </span>
          </li>
        );
      })}
    </ol>
  );
  if (bare) return strip;
  return (
    <section aria-label="This week" className="flex flex-col gap-3">
      <SectionLabel>This week</SectionLabel>
      {strip}
    </section>
  );
}

/** One routine as a card; its figures show while it is on, one per book and currency. `last` is
 * its last run in words (`lastRunWords`), null when it hasn't run. */
export function RoutineCard({
  r,
  last,
  next,
  fresh = false,
  onOpen,
  onSet,
  onFix,
  menu,
  raised = false,
}: {
  r: Routine;
  last: string | null;
  next: string | null;
  fresh?: boolean;
  onOpen?: () => void;
  onSet: (on: boolean) => void;
  /** Carries out a stuck routine's fix, with the user's answer when it asked a question. */
  onFix?: (answer?: string) => void;
  menu?: ReactNode;
  /** A stuck routine among quiet rows: raised, so it is not a quiet row (R49). */
  raised?: boolean;
}) {
  const worth = r.on && r.worth?.length ? r.worth : null;
  const oneBook = worth && worth.every((w) => w.book === worth[0]?.book) ? worth[0]?.book : null;
  return (
    <article
      aria-label={r.name}
      data-off={r.on ? undefined : ""}
      className={cn(
        "group/card flex flex-col gap-3 rounded-[16px] p-4",
        raised
          ? "raise"
          : "bg-paper-2 shadow-(--shadow-line) transition-shadow duration-200 hover:shadow-(--shadow-card)",
        fresh && "animate-flash",
      )}
    >
      <div className="flex items-start gap-3">
        <span className="grid size-9 flex-none place-items-center rounded-full bg-paper text-ink-2">
          <Icon name={r.icon ?? "repeat"} size="s" />
        </span>
        <button
          type="button"
          onClick={onOpen}
          disabled={!onOpen}
          className="flex min-w-0 flex-1 flex-col text-left"
        >
          <b className={cn("truncate font-medium", r.on ? "text-ink" : "text-ink-3")}>{r.name}</b>
          <span className="text-meta text-ink-3">
            {howOften(r)}
            {r.on && r.stuck ? " · stuck" : r.on && next ? ` · next ${next}` : ""}
            {!r.on ? ` · ${r.ended ? ENDED_WORDS[r.ended].word : "off"}` : ""}
          </span>
          {r.running && <span className="working text-meta">Running now</span>}
        </button>
        {worth && (
          <span
            className="flex flex-none flex-col items-end leading-tight"
            title={worth.map((w) => w.basis).join("; ")}
          >
            {worth.map((w) => (
              <span
                key={`${w.book} ${w.other?.currency ?? "USD"}`}
                className="inline-flex items-center gap-1.5 text-[1.125rem] font-medium tabular-nums"
              >
                <BookMark book={w.book} />
                {figure(w)}
              </span>
            ))}
            <span className="text-faint text-ink-3">
              {oneBook ? BOOK[oneBook].word.toLowerCase() : "in play"} this month
            </span>
          </span>
        )}
        <Switch on={r.on} onFlip={() => onSet(!r.on)} label={r.name} />
        {menu}
      </div>
      {r.does && (
        <p className={cn("m-0 line-clamp-2 text-meta", r.on ? "text-ink-2" : "text-ink-3")}>
          {r.does}
        </p>
      )}
      {r.on && r.stuck && <StuckLine stuck={r.stuck} onFix={onFix} />}
      {/* One line: off says so; on, its last run (a stuck one's Stuck line says where it stands). */}
      {(!r.on || !r.stuck) && (
        <p className="m-0 mt-auto truncate border-t border-hair-2 pt-2.5 text-faint text-ink-3">
          {!r.on
            ? r.ended
              ? ENDED_WORDS[r.ended].line
              : "Off: reads nothing until you switch it on"
            : last
              ? cap(last)
              : "Hasn't run yet"}
        </p>
      )}
    </article>
  );
}

/** Why a stuck routine can't run, and the one button that fixes it, or its question with a box
 * for the answer (GLOSSARY: Stuck routine). */
function StuckLine({
  stuck,
  onFix,
}: {
  stuck: NonNullable<Routine["stuck"]>;
  onFix?: (answer?: string) => void;
}) {
  const connectors = useConnectors().data?.connectors;
  const [answer, setAnswer] = useState("");
  if (stuck.fix === "answer")
    return (
      <form
        className="flex flex-col gap-2 rounded-inset bg-paper px-3 py-2 text-meta"
        onSubmit={(event) => {
          event.preventDefault();
          if (answer.trim()) onFix?.(answer.trim());
        }}
      >
        <span className="text-ink-2">Stuck: {stuck.reason}</span>
        <label className="flex flex-col gap-1 text-ink">
          {stuck.question}
          <input
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
            className="rounded-[6px] bg-paper-2 px-2 py-1 shadow-(--shadow-edge)"
          />
        </label>
        <Button
          type="submit"
          disabled={!onFix || !answer.trim()}
          variant="primary"
          size="sm"
          className="self-end"
        >
          Answer
        </Button>
      </form>
    );
  if (stuck.fix === "take_over") return <TakeOverLine reason={stuck.reason} onFix={onFix} />;
  const app = connectors?.find((each) => (each.connector ?? each.id) === stuck.connector);
  const fix =
    stuck.fix === "connect"
      ? `Reconnect ${app?.name ?? stuck.connector ?? "the app"}`
      : "Try again";
  return <StuckRow reason={stuck.reason} fix={fix} onPress={onFix && (() => onFix())} />;
}

/** "Stuck: {reason}" with its fix's button, when there is one, and what the fix shows below. */
function StuckRow({
  reason,
  fix,
  onPress,
  children,
}: {
  reason: string;
  fix?: string;
  onPress?: () => void;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2 rounded-inset bg-paper px-3 py-2 text-meta">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 text-ink-2">Stuck: {reason}</span>
        {fix && (
          <Button type="button" onClick={onPress} disabled={!onPress} variant="primary" size="sm">
            {fix}
          </Button>
        )}
      </div>
      {children}
    </div>
  );
}

/** A routine stuck on a sign-in: Take over gives the user the cloud computer on the card's own
 * Screen, made only then, and their Hand back tries the routine again, as a stuck card's does. */
function TakeOverLine({ reason, onFix }: { reason: string; onFix?: () => void }) {
  const engine = useEngine();
  const [screen, setScreen] = useState<Screen | null>(null);
  if (screen) return <TakenOver reason={reason} screen={screen} onFix={onFix} />;
  const takeOver = () => {
    const made = createScreen(engine, createSidePane());
    setScreen(made);
    void made.takeOver(true);
  };
  return <StuckRow reason={reason} fix="Take over" onPress={onFix && takeOver} />;
}

/** The card's Screen once the user took over: Take over again after each Hand back. */
function TakenOver({
  reason,
  screen,
  onFix,
}: {
  reason: string;
  screen: Screen;
  onFix?: () => void;
}) {
  const engine = useEngine();
  const { holder, handedBack } = useStore(screen.$screen);
  // Stopped as the card goes, and started again if React shows it again (strict mode).
  useEffect(() => {
    screen.start();
    return () => screen.stop();
  }, [screen]);
  // Each Hand back that went through tries the routine again, once.
  const holding = useRef(false);
  useEffect(() => {
    if (holder === "user") holding.current = true;
    else if (holding.current && handedBack) {
      holding.current = false;
      onFix?.();
    }
  }, [holder, handedBack, onFix]);
  return (
    <StuckRow
      reason={reason}
      fix={holder === "user" ? undefined : "Take over"}
      onPress={onFix && (() => void screen.takeOver(true))}
    >
      <ScreenPane engine={engine} screen={screen} />
    </StuckRow>
  );
}

export const CARDS = "grid grid-cols-2 gap-3.5 max-[900px]:grid-cols-1";
