// A routine of the user's as a row on Routines (the approved design, 2026-12-06): its switch, its
// name (which opens its runs), its area, when it runs and runs next, what its last run did, what
// its drafts put in play this month, a stuck one's reason with its one fix, Run now and its ⋯.
// What it does in the user's words is said to a screen reader, never the instruction Atlas keeps
// for its runs.
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { createScreen, type Screen } from "../../store/screen";
import { createSidePane } from "../../store/side-pane";
import { ScreenPane } from "../screen";
import "../screen/screen.css";
import { ENDED_WORDS, type Routine } from "../../api/routines";
import { figure, type Worth } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { Switch } from "../../components/ui/switch";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { cap } from "../../lib/words";
import { howOften, runNowLabel } from "./routine-words";
import { AreaTag, Tag } from "./RoutineRows";

/** One routine as a row. `last` is its last run in words (`lastRunWords`), null when it hasn't
 * run; `next` when it runs next, null when it runs on no clock. */
export function RoutineRow({
  r,
  last,
  next,
  fresh = false,
  onOpen,
  onSet,
  onFix,
  onRun,
  menu,
}: {
  r: Routine;
  last: string | null;
  next: string | null;
  fresh?: boolean;
  onOpen: () => void;
  onSet: (on: boolean) => void;
  /** Carries out a stuck routine's fix, with the user's answer when it asked a question. */
  onFix: (answer?: string) => void;
  onRun: () => void;
  menu: ReactNode;
}) {
  const said = useId();
  const stuck = r.on ? r.stuck : null;
  const ended = r.on || !r.ended ? null : ENDED_WORDS[r.ended];
  const when = [
    howOften(r),
    r.on && !stuck && next ? `next ${next}` : null,
    r.on ? null : (ended?.word ?? "off"),
  ]
    .filter(Boolean)
    .join(" · ");
  // What its last run did; off, why it reads nothing; stuck, its Stuck line says where it stands.
  const lastLine = !r.on
    ? (ended?.line ?? "Off: reads nothing until you switch it on")
    : stuck
      ? null
      : last
        ? cap(last)
        : "Hasn't run yet";
  return (
    <li
      data-routine={r.id}
      className={cn(
        "flex gap-3.5 border-t border-hair-2 px-[18px] py-4 first:border-t-0",
        stuck ? "items-start" : "items-center",
        fresh && "animate-flash",
      )}
    >
      <Switch on={r.on} onFlip={() => onSet(!r.on)} label={r.name} />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <button
            data-raw="row"
            type="button"
            {...ROVING_ROW}
            onClick={onOpen}
            aria-describedby={said}
            className={cn("min-w-0 text-left text-row font-medium", !r.on && "text-ink-3")}
          >
            {r.name}
          </button>
          <AreaTag area={r.area} />
          {stuck && <Tag warn>Stuck</Tag>}
        </div>
        <span id={said} className="flex flex-col gap-1">
          <span className="sr-only">{r.does}</span>
          <span className="text-meta text-ink-3">{when}</span>
          {r.running ? (
            <span className="working text-meta">Running now</span>
          ) : (
            lastLine && <span className="text-body text-ink-2">{lastLine}</span>
          )}
          {r.on && r.worth?.length ? (
            <span className="text-meta text-ink-2">
              Put <Figures worth={r.worth} /> in play this month
            </span>
          ) : null}
        </span>
        {stuck && <StuckLine stuck={stuck} onFix={onFix} />}
      </div>
      {r.on && !stuck && (
        <Button variant="ghost" size="icon" aria-label={runNowLabel(r.name)} onClick={onRun}>
          <Icon name="play" size="s" />
        </Button>
      )}
      {menu}
    </li>
  );
}

/** Each figure as its book's dot then the figure, one per book and currency, in money's weight. */
export function Figures({ worth }: { worth: readonly Worth[] }) {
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

/** Why a stuck routine can't run, and the one button that fixes it, or its question with a box
 * for the answer. */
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
