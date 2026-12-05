// Routine scope, built-in controls, suggestions and a routine's panel with each of its runs.
import { useEffect, useRef, useState } from "react";
import { OpenLayer } from "../../components/open-layer";
import { type ConnectFirst, ConnectToRun } from "./ConnectToRun";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { cn } from "../../lib/utils";
import { WebhookSetup } from "./WebhookSetup";
import { useNavigator } from "../../store/nav";
import {
  ENDED_WORDS,
  type Routine,
  type RoutineSuggestion,
  endsSaid,
  useRunWords,
  watchingSaid,
} from "../../api/routines";
import { Drawer } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Mark } from "../../components/mark";
import { ProposalCard } from "../../components/proposal-card";
import { Button } from "../../components/ui/button";
import { cap } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { press } from "../../store/voice";
import { RoutineAutomationFacts } from "./RoutineAutomationFacts";
import { LIST, ModeSwitch, Named, ROW } from "./RoutineRows";
import { READS_NOTHING, type RunRow, howOften, plainLine, waitsOn } from "./routine-words";
import { RunMark } from "./RunMark";
import { SuggestionStakes } from "./SuggestionStakes";
import { CardCloses, CardMainKey, RovingCards } from "../../components/card-frame";
import { HomeRow, HomeRows } from "../home";
import { after, nextFrame } from "../../lib/timers";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";

/** How long an open suggestion takes to close before its row is drawn. */
export const CLOSE_MS = 150;
import { WorthLine } from "../approvals";
import { Facts } from "../person";

const LIMITS = [
  { term: "May", value: "Read and draft, and send what one of your rules lets go" },
  { term: "Always asks", value: "Before it pays, buys or deletes for good" },
];
const OFFLINE = "Atlas hasn't answered yet. Try again when it's back.";

export function BuiltInsSheet({
  rows,
  lastOf,
  onSet,
  onConnect,
  onClose,
}: {
  rows: readonly Routine[];
  lastOf: (r: Routine) => string | null;
  onSet: (r: Routine, on: boolean) => void;
  onConnect: (r: Routine) => void;
  onClose: () => void;
}) {
  return (
    <Drawer title="Built-in routines" onClose={onClose}>
      <p className="m-0 text-meta text-ink-2">
        Atlas runs these for everyone, from day one, as part of staying ahead of your day. Off means
        it reads nothing. Draft means it works and drafts; a draft waits on its card for your Send
        unless one of your rules lets it go.
      </p>
      <ul aria-label="Built-in routines" className={LIST}>
        {rows.map((r) => {
          const last = lastOf(r);
          return (
            <li key={r.id} className={ROW}>
              <Mark icon={r.icon ?? "repeat"} />
              <span className="flex min-w-0 flex-col gap-0.5">
                <Named name={r.name} quiet={!r.on}>
                  {r.does}
                </Named>
                <span className="mt-0.5 flex items-center gap-1.5 text-faint text-ink-3">
                  <Icon name="repeat" size="xs" />
                  <span>
                    {r.cadence}
                    {r.on ? (last ? ` · ${last}` : "") : ` · ${READS_NOTHING}`}
                  </span>
                </span>
              </span>
              <div className="flex items-center gap-1.5">
                {r.on && waitsOn(r) && (
                  <Button size="sm" onClick={() => onConnect(r)}>
                    <Icon name="plug" size="xs" />
                    Connect
                  </Button>
                )}
                <ModeSwitch r={r} onSet={(on) => onSet(r, on)} />
              </div>
            </li>
          );
        })}
      </ul>
      <Facts facts={LIMITS} />
    </Drawer>
  );
}

export interface RunReview {
  id: string;
  tab?: string;
}

export function RoutineRuns({
  r,
  rows,
  unread,
  next,
  onClose,
  onDraft,
  onPause,
  onRun,
  onEdit,
  onDelete,
  onStop,
  reviewOf,
  nothingToRun,
  connectToRun,
}: {
  r: Routine;
  rows: readonly RunRow[];
  unread: boolean;
  next: string | null;
  onClose: () => void;
  onDraft: () => void;
  onPause: () => void;
  onRun: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onStop?: () => void;
  reviewOf?: (taskId: string) => RunReview | undefined;
  nothingToRun?: string;
  connectToRun?: ConnectFirst;
}) {
  const navigator = useNavigator();
  const none: RunRow = unread
    ? {
        at: "Atlas can't read its runs right now",
        outcome: "",
        text: "They come back when Atlas does.",
        found: false,
      }
    : {
        at: "Hasn't run yet",
        outcome: "",
        text: next
          ? `Its first run is ${next}.`
          : r.builtIn
            ? "Each brief lands on Home, under Today."
            : "What each run finds comes to Home, and anything waiting for you to Needs you.",
        found: false,
      };
  return (
    <Drawer
      title={r.name}
      onClose={onClose}
      foot={
        <RunsKeys
          r={r}
          onEdit={onEdit}
          onDraft={onDraft}
          onPause={onPause}
          onRun={onRun}
          onDelete={onDelete}
          onStop={onStop}
          nothingToRun={nothingToRun}
        />
      }
    >
      {r.does && <p className="m-0 text-meta text-ink">{r.does}</p>}
      {connectToRun && <ConnectToRun connect={connectToRun} />}
      {r.on &&
        r.worth?.map((worth) => (
          <WorthLine key={`${worth.book} ${worth.other?.currency ?? "USD"}`} worth={worth} />
        ))}
      <Facts
        facts={[
          { term: "How often", value: howOften(r) },
          ...(r.on && next ? [{ term: "Next", value: cap(next) }] : []),
          ...(r.builtIn || r.trigger?.kind === "once"
            ? []
            : [{ term: "Ends", value: endsSaid(r.endsAt) ?? "When you stop it" }]),
          ...(r.on
            ? []
            : [{ term: "Mode", value: r.ended ? ENDED_WORDS[r.ended].line : cap(READS_NOTHING) }]),
        ]}
      />
      <details className="group text-meta">
        <summary className="cursor-pointer list-none text-ink-3 hover:text-ink [&::-webkit-details-marker]:hidden">
          <Icon name="chev" size="xs" className="mr-1 inline group-open:rotate-90" />
          How it runs
        </summary>
        <div className="pt-2">
          <Facts
            facts={[
              { term: "Memory", value: "Remembers previous work automatically" },
              {
                term: "Delivery",
                value: "What it finds comes to you; a run with nothing new stays here quietly",
              },
              ...(watchingSaid(r.trigger)
                ? [
                    {
                      term: "Watches",
                      value: `${watchingSaid(r.trigger).replace(/^watching /, "")}; an unchanged one costs nothing`,
                    },
                  ]
                : []),
            ]}
          />
        </div>
      </details>
      <RoutineAutomationFacts r={r} />
      {r.trigger?.kind === "event" && r.trigger.source === "custom.webhook" && (
        <WebhookSetup key={r.id} routineId={r.id} enabled={r.on} />
      )}
      {Array.isArray(r.memory?.progress?.pending_items) &&
        r.memory.progress.pending_items.length > 0 && (
          <p className="m-0 text-meta text-ink-2">
            Unfinished work: {r.memory.progress.pending_items.map(String).join(", ")}
          </p>
        )}
      <h3 className="label m-0">Recent runs</h3>
      <ul aria-label="Recent runs" className={LIST}>
        {(rows.length ? rows : [none]).map((run) => {
          const review = run.taskId ? reviewOf?.(run.taskId) : undefined;
          return (
            <RunLine
              key={`${run.at}:${run.taskId ?? run.outcome}`}
              routineId={r.id}
              run={run}
              review={review}
              onReview={review && (() => navigator.go("approvals", review))}
              onDocument={
                run.documentId ? () => navigator.go("documents", { id: run.documentId }) : undefined
              }
            />
          );
        })}
      </ul>
    </Drawer>
  );
}

const CUT_CHARS = 140;

function RunLine({
  routineId,
  run,
  review,
  onReview,
  onDocument,
}: {
  routineId: string;
  run: RunRow;
  review?: RunReview;
  onReview?: () => void;
  onDocument?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const whole = useRunWords(routineId, run, open);
  const line = plainLine(run.text);
  const cut =
    run.cut || run.text.length > CUT_CHARS || run.text.split("\n").filter(Boolean).length > 2;
  const head = (
    <>
      <RunMark state={review ? "waiting" : run.found ? "found" : "quiet"} book={run.book} />
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-meta">
          <b className="font-medium text-ink">{run.at}</b>
          {run.outcome && <span className="text-ink-3"> · {run.outcome}</span>}
        </span>
        {line && !open && <span className="line-clamp-2 text-faint text-ink-2">{line}</span>}
      </span>
    </>
  );
  const face = "grid grid-cols-[14px_minmax(0,1fr)] items-start gap-x-3 text-left";
  return (
    <li
      className={cn(
        "grid grid-cols-[minmax(0,1fr)_auto] items-start gap-3 px-4 py-3",
        open && "bg-paper",
      )}
    >
      <div className="flex min-w-0 flex-col">
        {cut ? (
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className={cn(face, "w-full rounded-[6px]")}
          >
            {head}
          </button>
        ) : (
          <div className={face}>{head}</div>
        )}
        {open && (
          <div className="mt-2 ml-[26px] border-t border-dashed border-hair pt-2 text-faint text-ink-2">
            <Markdown text={withoutMedia(whole.text)} />
            {whole.reading && (
              <p role="status" className="m-0 text-ink-3">
                Reading the rest.
              </p>
            )}
            {whole.failed && (
              <p role="alert" className="m-0 flex items-center gap-2 text-ink-3">
                Atlas couldn&apos;t read the rest.
                <Button size="sm" variant="ghost" onClick={whole.retry}>
                  Try again
                </Button>
              </p>
            )}
          </div>
        )}
      </div>
      {review && onReview ? (
        <Button size="sm" variant="primary" title="Opens it on Needs you" onClick={onReview}>
          Review
        </Button>
      ) : onDocument ? (
        <Button size="sm" onClick={onDocument}>
          Open the brief
        </Button>
      ) : null}
    </li>
  );
}

function RunsKeys({
  r,
  onEdit,
  onDraft,
  onPause,
  onRun,
  onDelete,
  onStop,
  nothingToRun,
}: {
  r: Routine;
  onEdit: () => void;
  onDraft: () => void;
  onPause: () => void;
  onRun: () => void;
  onDelete: () => void;
  onStop?: () => void;
  nothingToRun?: string;
}) {
  const offline = useOffline();
  const why = offline ? OFFLINE : undefined;
  return (
    <>
      {!r.on && !r.ended ? (
        <Button variant="primary" disabled={offline} title={why} onClick={onDraft}>
          <Icon name="repeat" size="s" />
          Resume
        </Button>
      ) : r.on && nothingToRun ? (
        <p role="status" className="m-0 self-center text-meta text-ink-2">
          {nothingToRun}
        </p>
      ) : r.on ? (
        <Button
          variant="primary"
          disabled={offline || r.running}
          aria-busy={r.running || undefined}
          title={why}
          onClick={onRun}
        >
          <Icon name={r.running ? "clock" : "play"} size="s" />
          {r.running ? "Running now" : "Run it now"}
        </Button>
      ) : null}
      {!r.builtIn && (
        <Button variant="quiet" disabled={offline} title={why} onClick={onEdit}>
          <Icon name="pen" size="s" />
          Edit
        </Button>
      )}
      {r.on && (
        <Button variant="quiet" disabled={offline} title={why} onClick={onPause}>
          Pause
        </Button>
      )}
      {onStop && r.automation && ["active", "paused"].includes(r.automation.state) && (
        <Button variant="deny" disabled={offline} title={why} onClick={onStop}>
          Stop this goal
        </Button>
      )}
      {!r.builtIn && (
        <Button variant="deny" disabled={offline} title={why} onClick={onDelete}>
          <Icon name="trash" size="s" />
          Delete
        </Button>
      )}
    </>
  );
}

export const FOCUS_FRAMES = 60;

/** Focuses what `selector` names once React has drawn it, each frame for about a second: React can
 * draw a change made in a timer after the next frame. */
function focusWhenDrawn(selector: string, press: PressNote): void {
  let placed = false;
  let moved = false;
  const onFocus = (event: FocusEvent) => {
    if (placed && event.target !== document.querySelector(selector)) moved = true;
  };
  document.addEventListener("focusin", onFocus);
  const look = (frames: number) =>
    nextFrame(() => {
      const here = document.querySelector<HTMLElement>(selector);
      const active = document.activeElement;
      const lost =
        !active || active === document.body || active.tagName === "MAIN" || !active.isConnected;
      const over =
        (!placed && !focusFree(document.querySelector("main"), press)) ||
        (placed && (moved || (!lost && active !== here)));
      if (!over && here && active !== here && (!placed || lost)) {
        here.focus();
        placed = placed || document.activeElement === here;
      }
      if (over || frames === 0) document.removeEventListener("focusin", onFocus);
      else look(frames - 1);
    });
  look(FOCUS_FRAMES);
}

export function Suggestions({
  list,
  busy,
  onAdd,
  onDismiss,
}: {
  list: readonly RoutineSuggestion[];
  busy: string | null;
  onAdd: (s: RoutineSuggestion) => void;
  onDismiss: (s: RoutineSuggestion) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [closing, setClosing] = useState<string | null>(null);
  const closedBy = useRef<PressNote | null>(null);
  const opening = (s: RoutineSuggestion) => {
    setClosing(null);
    setOpen(s.id);
    focusWhenDrawn(`[data-suggestion="${CSS.escape(s.id)}"] section`, notePress());
  };
  const closed = (id: string) => {
    setClosing(null);
    setOpen(null);
    focusWhenDrawn(`[data-suggestion-row="${CSS.escape(id)}"]`, closedBy.current ?? notePress());
    closedBy.current = null;
  };
  useEffect(() => {
    if (!closing) return;
    return after(CLOSE_MS, () => closed(closing));
  }, [closing]);
  const close = (id: string) => () => {
    closedBy.current = notePress();
    if (prefersReducedMotion()) closed(id);
    else setClosing(id);
  };
  return (
    <HomeRows>
      {list.map((s) =>
        open === s.id ? (
          <li key={s.id}>
            <OpenLayer onClose={close(s.id)}>
              <div
                data-suggestion={s.id}
                className={cn(
                  "motion-reduce:animate-none has-[.dotlight]:my-5",
                  closing === s.id ? "animate-close" : "animate-open",
                )}
              >
                <RovingCards value>
                  <CardCloses value={close(s.id)}>
                    <ProposalCard
                      id={`routine-suggestion-${s.id}`}
                      icon="repeat"
                      kind="Suggestion"
                      meta={cap(s.cadence)}
                      why={s.evidence}
                      title={s.name}
                      waiting
                      aimOnShow
                      doing="Adding the routine"
                      yesWord="Add"
                      onVerb={(verb) =>
                        verb === "dismiss" || verb === "not_now"
                          ? onDismiss(s)
                          : verb === "approve" && onAdd(s)
                      }
                      say={[
                        {
                          words: "Add it",
                          run: () => press(`routine-suggestion-${s.id}`, "approve", "Add it"),
                        },
                        { words: "Not now", run: () => onDismiss(s) },
                      ]}
                      keys={
                        <>
                          <Button
                            variant="decline"
                            size="sm"
                            disabled={busy === s.id}
                            onClick={() => onDismiss(s)}
                          >
                            Dismiss
                          </Button>
                          <CardMainKey
                            disabled={busy === s.id}
                            aria-busy={busy === s.id || undefined}
                            onClick={() =>
                              press(`routine-suggestion-${s.id}`, "approve", "Add routine")
                            }
                          >
                            <Icon name="plus" size="s" />
                            Add routine
                          </CardMainKey>
                        </>
                      }
                    >
                      <p className="m-0 text-meta text-ink-2">{cap(s.what)}</p>
                      <SuggestionStakes suggestion={s} />
                    </ProposalCard>
                  </CardCloses>
                </RovingCards>
              </div>
            </OpenLayer>
          </li>
        ) : (
          <HomeRow
            key={s.id}
            title={s.name}
            end={<span className="whitespace-nowrap">{cap(s.cadence)}</span>}
            label={s.name}
            description={`Suggestion, ${cap(s.cadence)}. ${cap(s.what)}`}
            expanded={false}
            onOpen={() => opening(s)}
            data={{ "data-suggestion-row": s.id }}
          />
        ),
      )}
    </HomeRows>
  );
}
