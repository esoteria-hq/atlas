// A routine of the user's as a row on Routines. What it does in the user's words is said to a
// screen reader, never the instruction Atlas keeps for its runs.
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useContext, useEffect, useId, useRef, useState } from "react";
import { connectorId, useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { createScreen, type Screen } from "../../store/screen";
import { createSidePane } from "../../store/side-pane";
import { ScreenPane } from "../screen";
import "../screen/screen.css";
import { ENDED_WORDS, type Routine, routineLinkedCanvases } from "../../api/routines";
import { figure, type CardWorth } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { Icon } from "../../components/icon";
import { Switch } from "../../components/ui/switch";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { cap } from "../../lib/words";
import { howOften, runCountWords, runNowLabel, stopReasonLabel } from "./routine-words";
import { NavigatorContext } from "../../store/nav";
import { openPiece } from "../make";
import { AreaTag, Tag } from "./RoutineRows";
import { FIELD_LOOK } from "../../components/ui/field";

export function RoutineRow({
  r,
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
  const stuck = r.on ? r.stuck : null;
  const ended = r.on || !r.schedule?.ended ? null : ENDED_WORDS[r.schedule.ended];
  const counts = runCountWords(r);
  const pauseReason = !r.on && !ended ? stopReasonLabel(r.stopReason, r.stopNote) : null;
  const when = [
    howOften(r, zone),
    r.on && !stuck && next ? `next ${next}` : null,
    counts,
    r.on ? null : (ended?.word ?? "off"),
  ]
    .filter(Boolean)
    .join(" · ");
  const lastLine = !r.on
    ? (ended?.line ??
      (pauseReason ? `Off: ${pauseReason}` : "Off: reads nothing until you switch it on"))
    : stuck
      ? null
      : last
        ? cap(last)
        : "Hasn't run yet";
  return (
    <li
      data-routine={r.id}
      className={cn(
        "flex gap-3.5 border-t border-hair-2 px-sheet py-4 first:border-t-0",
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
            onPointerEnter={onAhead}
            onFocus={onAhead}
            aria-describedby={said}
            className={cn("min-w-0 text-left text-row font-medium", !r.on && "text-ink-3")}
          >
            {r.name}
          </button>
          <AreaTag area={r.display?.area} />
          {r.on && r.muted && <Tag>Muted</Tag>}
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
        {linkedCanvases.length > 0 && (
          <div className="mt-1 flex flex-wrap items-center gap-2 text-meta text-ink-3">
            {linkedCanvases.map((canvas) => (
              <span key={canvas.canvasId} className="inline-flex items-center gap-1.5">
                <Icon name="dashboard" size="xs" />
                <span className="truncate">{canvas.title}</span>
                {navigator && (
                  <Button
                    type="button"
                    size="sm"
                    variant="quiet"
                    onClick={() => openPiece(navigator, `of:${canvas.canvasId}`)}
                  >
                    Open in Make
                  </Button>
                )}
              </span>
            ))}
          </div>
        )}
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
            className={`${FIELD_LOOK} px-2 py-1 shadow-(--shadow-edge)`}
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
