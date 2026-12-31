// A routine of the user's as a card on Routines. What it does in the user's words is said to a
// screen reader, never the instruction Atlas keeps for its runs.
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useContext, useEffect, useId, useRef, useState } from "react";
import { connectorId, useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { createScreen, type Screen } from "../../store/screen";
import { createSidePane } from "../../store/side-pane";
import { ScreenPane } from "../screen";
import "../screen/screen.css";
import { type Routine, routineLinkedCanvases } from "../../api/routines";
import { figure, type CardWorth } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { Switch } from "../../components/ui/switch";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { cap, bookWord } from "../../lib/words";
import { howOften, runCountWords, runNowLabel, saidClock, stopReasonLabel } from "./routine-words";
import { NavigatorContext } from "../../store/nav";
import { openPiece } from "../make";
import { areaById } from "../work";
import { rhythmOf, saidRhythm } from "./rhythm";
import { RoutineCard } from "./RoutineCard";
import { routineLooks } from "./routine-looks";
import { clockOf, isEnded } from "./runs-ahead";
import { usePullOf } from "./week-lit";
import { Tag } from "./RoutineRows";
import { FIELD_LOOK } from "../../components/ui/field";

export function RoutineRow({
  r,
  now,
  zone,
  last,
  next,
  fresh = false,
  onOpen,
  onAhead,
  onSet,
  onFix,
  onRun,
  menu,
}: {
  r: Routine;
  now: Date;
  zone?: string | null | undefined;
  last: string | null;
  next: string | null;
  fresh?: boolean;
  onOpen: () => void;
  /** The pointer or the keyboard reached it, so what opening it reads can be read ahead. */
  onAhead: () => void;
  onSet: (on: boolean) => void;
  onFix: (answer?: string) => void;
  onRun: () => void;
  menu: ReactNode;
}) {
  const navigator = useContext(NavigatorContext);
  const linkedCanvases = routineLinkedCanvases(r);
  const said = useId();
  const pull = usePullOf(r.id);
  const stuck = r.on ? r.stuck : null;
  const ended = r.on ? null : isEnded(r);
  const counts = runCountWords(r);
  const pauseReason = !r.on && !ended ? stopReasonLabel(r.stopReason, r.stopNote) : null;
  const often = pull ? saidClock(pull.clock, now, zone) : howOften(r, zone);
  const lastLine = !r.on
    ? (ended?.line ??
      (pauseReason ? `Off: ${pauseReason}` : "Off: reads nothing until you switch it on"))
    : stuck
      ? null
      : last
        ? cap(last)
        : "Hasn't run yet";
  const area = r.display?.area ? areaById(r.display.area) : null;
  const failed = r.on && (r.failureCount ?? 0) > 0;
  const looks = routineLooks(r);
  const clock = clockOf(r, zone);
  return (
    <RoutineCard
      id={r.id}
      data-routine={r.id}
      className={cn("group", fresh && "animate-flash")}
      looks={looks}
      waits={!!stuck}
      dim={!r.on}
      wide={!!stuck}
      // A question needs the room.
      rhythm={
        stuck?.fix === "answer"
          ? undefined
          : (rhythmOf(r.schedule?.trigger) ?? saidRhythm(r.cadence))
      }
      ghost={
        !r.on && !ended && clock?.kind === "cron"
          ? { ...looks, id: r.id, name: r.name, cron: clock.cron }
          : null
      }
      now={now}
      zone={zone}
      corner={
        <>
          {r.on && r.muted && <Tag>Muted</Tag>}
          {failed && !stuck && <Tag>{r.failureCount} failed</Tag>}
          {stuck && (
            <span data-stuck="" className="flex">
              {menu}
            </span>
          )}
          <span className="ml-1 flex">
            <Switch on={r.on} onFlip={() => onSet(!r.on)} label={r.name} />
          </span>
        </>
      }
      below={
        stuck || linkedCanvases.length > 0 ? (
          <div className="flex flex-col gap-2">
            {stuck && <StuckLine stuck={stuck} onFix={onFix} />}
            {linkedCanvases.map((canvas) => (
              <span
                key={canvas.canvasId}
                className="flex items-center gap-1.5 text-meta text-ink-3"
              >
                <Icon name="dashboard" size="xs" className="flex-none" />
                <span className="min-w-0 flex-1 truncate">{canvas.title}</span>
                {navigator && (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => openPiece(navigator, `of:${canvas.canvasId}`)}
                  >
                    Open in Make
                  </Button>
                )}
              </span>
            ))}
          </div>
        ) : undefined
      }
      foot={
        // Stuck, its one key is the fix.
        !stuck && (
          <>
            <span className="min-w-0 flex-1 truncate">
              {r.running ? (
                <span className="working">Running now</span>
              ) : r.on ? (
                !pull && next && `Next ${next}`
              ) : (
                (ended?.word ?? "Off")
              )}
            </span>
            {r.on && (
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={runNowLabel(r.name)}
                onClick={onRun}
              >
                <Icon name="play" size="s" />
              </Button>
            )}
            {menu}
          </>
        )
      }
    >
      <div className="flex min-w-0 items-start gap-2">
        <button
          data-raw="row"
          type="button"
          {...ROVING_ROW}
          onClick={onOpen}
          onPointerEnter={onAhead}
          onFocus={onAhead}
          aria-describedby={said}
          title={r.name}
          className={cn(
            "routine-open line-clamp-2 min-w-0 text-left text-row leading-[1.3] font-medium [overflow-wrap:anywhere]",
            !r.on && "text-ink-3",
          )}
        >
          {r.name}
        </button>
        {area && <span className="sr-only">{area.label}</span>}
      </div>
      <span id={said} className="contents text-meta text-ink-3">
        <span className="sr-only">
          {[r.does, r.on && !stuck && next ? `next ${next}` : null, counts]
            .filter(Boolean)
            .join(" ")}
        </span>{" "}
        <span className={cn("line-clamp-2", r.on && "text-ink-2", pull && "font-medium text-ink")}>
          {often}
        </span>{" "}
        {!r.running && lastLine && (
          // Off with no reason is what the switch says already, and ended the card's foot.
          <LastRun words={lastLine} hidden={!r.on && !pauseReason} />
        )}
        {r.on && r.worth?.length ? (
          <span className="truncate text-ink-2">
            <span className="sr-only">Put </span>
            <Figures worth={r.worth} /> in play<span className="sr-only"> this month</span>
          </span>
        ) : null}
      </span>
    </RoutineCard>
  );
}

/** What it last did over when: a card with no room for both keeps the first. */
export function LastRun({ words, hidden = false }: { words: string; hidden?: boolean }) {
  const cut = words.startsWith("Last run ") ? words.indexOf(" · ") : -1;
  if (hidden) return <span className="sr-only">{words}</span>;
  if (cut < 0)
    return (
      <span title={words} className="line-clamp-2 flex-none">
        {words}
      </span>
    );
  return (
    <>
      <span title={words} className="truncate">
        {cap(words.slice(cut + 3))}
      </span>{" "}
      <span className="truncate">{words.slice(0, cut)}</span>
    </>
  );
}

export function Figures({ worth }: { worth: readonly CardWorth[] }) {
  return (
    <span>
      {worth.map((w, i) => (
        <Fragment key={`${w.book} ${w.other?.currency ?? "USD"} ${i}`}>
          {i > 0 && (worth.length === 2 ? " and " : i === worth.length - 1 ? ", and " : ", ")}
          <span
            title={w.basis || undefined}
            className="inline-flex items-center gap-1 font-bold text-ink"
          >
            <BookMark book={w.book} />
            {figure(w)}
            <span className="sr-only"> {bookWord(w.book)}</span>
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
  const field = useId();
  if (stuck.fix === "answer")
    return (
      <form
        className="flex flex-col gap-2 text-meta"
        onSubmit={(event) => {
          event.preventDefault();
          if (answer.trim()) onFix?.(answer.trim());
        }}
      >
        <span className="text-ink-2">Stuck: {stuck.reason}</span>
        <label className="text-ink" htmlFor={field}>
          {stuck.question}
        </label>
        <span className="flex gap-2">
          <input
            id={field}
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
            className={`${FIELD_LOOK} h-[30px] min-w-0 flex-1 px-2 shadow-(--shadow-edge)`}
          />
          <Button type="submit" disabled={!onFix || !answer.trim()} variant="primary" size="sm">
            Answer
          </Button>
        </span>
      </form>
    );
  if (stuck.fix === "take_over") return <TakeOverLine reason={stuck.reason} onFix={onFix} />;
  const app = connectors?.find((each) => connectorId(each) === stuck.connector);
  const fix =
    stuck.fix === "connect"
      ? `Reconnect ${app?.name ?? stuck.connector ?? "the app"}`
      : "Try again";
  return <StuckRow reason={stuck.reason} fix={fix} onPress={onFix && (() => onFix())} />;
}

function StuckRow({
  reason,
  fix,
  onPress,
  children,
}: {
  reason: string;
  fix?: string | undefined;
  onPress?: (() => void) | undefined;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2 text-meta">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-[180px] flex-1 text-ink-2">Stuck: {reason}</span>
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

function TakeOverLine({ reason, onFix }: { reason: string; onFix?: (() => void) | undefined }) {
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

function TakenOver({
  reason,
  screen,
  onFix,
}: {
  reason: string;
  screen: Screen;
  onFix?: (() => void) | undefined;
}) {
  const engine = useEngine();
  const { holder, handedBack } = useStore(screen.$screen);
  // Stopped as the card goes, and started again if React shows it again (strict mode).
  useEffect(() => {
    screen.start();
    return () => screen.stop();
  }, [screen]);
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
