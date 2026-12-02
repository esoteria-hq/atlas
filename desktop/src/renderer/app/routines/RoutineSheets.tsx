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

/** How long an open suggestion takes to close back to its row (`--animate-close`). */
const CLOSE_MS = 150;
import { WorthLine } from "../approvals";
import { Facts } from "../person";

const LIMITS = [
  { term: "May", value: "Read and draft, and send what one of your rules lets go" },
  { term: "Always asks", value: "Before it pays, buys or deletes for good" },
];
/** Why a change can't be made now. */
const OFFLINE = "Atlas hasn't answered yet. Try again when it's back.";

/** Manage: the built-in routines and their switches. Atlas runs them for everyone as part of
 * staying ahead of the rep's day; Off means it reads nothing, Draft means it works and drafts, each
 * draft waiting on its card unless one of the user's Auto Review rules lets it go. */
export function BuiltInsSheet({
  rows,
  lastOf,
  onSet,
  onConnect,
  onClose,
}: {
  rows: readonly Routine[];
  /** A routine's last run in words, or null. */
  lastOf: (r: Routine) => string | null;
  onSet: (r: Routine, on: boolean) => void;
  /** Connectors, on the shelf of the tool a routine waits on. */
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

/** Where Review takes the user for a run that left something waiting for them on Needs you: its
 * card (`id`, the run's execution) and, for a draft or another approval, that card (`tab`). */
export interface RunReview {
  id: string;
  tab?: string;
}

/** A routine and its runs this week (the issue's approved panel,
 * .scratch/verification-2026-11-03/issues/73-routine-cards-in-the-users-words.md): what it does in
 * the user's words (never the instruction Atlas keeps for its runs), how often, when next and when
 * it ends, how every routine runs (folded), and each run as a row. Its keys: Run it now (or Resume,
 * when it's off), Edit, Pause and Delete (Edit and Delete for the user's own only); none while
 * Atlas hasn't answered. */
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
  /** Atlas couldn't read the week's runs. */
  unread: boolean;
  /** When it runs next, in words; null when it has no clock. */
  next: string | null;
  onClose: () => void;
  onDraft: () => void;
  onPause: () => void;
  onRun: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onStop?: () => void;
  /** Where a run's Review goes, for a run that left something waiting for the user. */
  reviewOf?: (taskId: string) => RunReview | undefined;
  /** Atlas's sentence for why Run it now had nothing to run on, which stands in its place. */
  nothingToRun?: string;
  /** What Run it now needs connected first, a Connect card in the sheet. */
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
      {/* What its work put in play this month, with the same "How?" as a card's. */}
      {r.on &&
        r.worth?.map((worth) => (
          <WorthLine key={`${worth.book} ${worth.other?.currency ?? "USD"}`} worth={worth} />
        ))}
      <Facts
        facts={[
          { term: "How often", value: howOften(r) },
          ...(r.on && next ? [{ term: "Next", value: cap(next) }] : []),
          // A routine that runs once ends with its run: it has no end to say.
          ...(r.builtIn || r.trigger?.kind === "once"
            ? []
            : [{ term: "Ends", value: endsSaid(r.endsAt) ?? "When you stop it" }]),
          // Its switch already says it's on; only off is news.
          ...(r.on
            ? []
            : [{ term: "Mode", value: r.ended ? ENDED_WORDS[r.ended].line : cap(READS_NOTHING) }]),
        ]}
      />
      {/* How every routine runs reads the same on each; folded, one press away (round 8 sweep). */}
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
      {/* What its runs left to finish; what each found is its own row below. */}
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

/** A run's words longer than this many characters, or than two lines, are cut in its row. */
const CUT_CHARS = 140;

/** One run as a row: its mark (`RunMark`: the pause mark while something of it waits for the user;
 * a dot when it found something, in its book's colour when that carries money, else ink; the faint
 * dot when nothing was new), when in bold, its short outcome and two lines of what it said. A row whose
 * words are cut opens in place to show the rest, read then when Atlas listed only their start.
 * Only a run that left something for the user has a key, Review, to that card on Needs you; a
 * brief's run opens the brief it wrote. */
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
      {/* A finished one-off or an ended goal can't run again: switching it on says why. */}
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
      {/* Atlas's own routines are switched (the Morning brief's time too, on its row), never
          rewritten. */}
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
      {/* Atlas's own routines switch off; only the rep's own are deleted. */}
      {!r.builtIn && (
        <Button variant="deny" disabled={offline} title={why} onClick={onDelete}>
          <Icon name="trash" size="s" />
          Delete
        </Button>
      )}
    </>
  );
}

/** How many frames focus waits for what an open or a close draws (about a second). */
const FOCUS_FRAMES = 60;

/** R146 (G8): puts focus on what `selector` names once React has drawn it, trying each frame for
 * about a second, never from one frame alone. React draws a change made in a timer (the close's
 * 150 ms) in a task of its own, which can come after the next frame: the one look then found the
 * open card still drawn and no row, focused nothing, and the card that held focus was removed
 * (focus on nothing, once in 11 at 1280x800), as D-b1 was on Needs you. Once it has focused it, it
 * keeps it there for the rest of that second only while focus stays on it or drops to nothing (it
 * was drawn again); it stops once the user put focus somewhere else that is still on the page, and
 * never takes focus they moved before it was drawn (`focusFree`). */
function focusWhenDrawn(selector: string, press: PressNote): void {
  let placed = false;
  // The user's own move after it was placed, heard as it happens: a move and a drop inside one
  // frame (the place moved to removed by a read) is still their move, not a drop.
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
      // The first time it shows it takes focus by the rule for a wait the user's press began
      // (`focusFree`); after that only when focus was dropped, and never once the user has put it
      // somewhere else (it stops there, whatever happens to that place later).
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

/** Suggested by Atlas, as rows (REDESIGN-R5 09): each its mark, its name and its cadence at the
 * right end. Return or a click opens one in place as its suggestion card, lit, with what Atlas saw,
 * Dismiss and Add routine; one open at a time; Escape closes it back to its row. On arrival none
 * is open and none is lit. */
export function Suggestions({
  list,
  busy,
  onAdd,
  onDismiss,
}: {
  list: readonly RoutineSuggestion[];
  /** The suggestion a press is on its way for. */
  busy: string | null;
  onAdd: (s: RoutineSuggestion) => void;
  onDismiss: (s: RoutineSuggestion) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [closing, setClosing] = useState<string | null>(null);
  // What held focus at the press that began a close, noted there, before the close plays out.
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
  // The close plays out (`animate-close`, 150 ms), then the card is its row.
  useEffect(() => {
    if (!closing) return;
    return after(CLOSE_MS, () => closed(closing));
  }, [closing]);
  // Escape closes it wherever focus is (Rule B, `OpenLayer`).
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
                // Lit, 20 px clear above and below for the dot light (R26).
                className={cn(
                  "motion-reduce:animate-none has-[.dotlight]:my-5",
                  closing === s.id ? "animate-close" : "animate-open",
                )}
              >
                <RovingCards value>
                  <CardCloses value={close(s.id)}>
                    {/* Atlas is offering: the card every proactive thing wears, lit as the user opens
                    it, so "add it" means it (components/proposal-card.tsx). */}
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
                      // Its yes word: "Add it" (or "add", "add it now") said is its Add routine,
                      // read without the model; with none, "Add it" read as nothing and went into
                      // a new chat. "Add", not "Add it": the engine's guard takes each word of it.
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
                          {/* Waits out the same Undo as every pressed yes; Dismiss's own toast has
                          Undo. */}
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
