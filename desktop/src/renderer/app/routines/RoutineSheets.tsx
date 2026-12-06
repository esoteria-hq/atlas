// A routine's panel with each of its runs.
import { useState } from "react";
import { type ConnectFirst, ConnectToRun } from "./ConnectToRun";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { cn } from "../../lib/utils";
import { WebhookSetup } from "./WebhookSetup";
import { useNavigator } from "../../store/nav";
import { ENDED_WORDS, type Routine, endsSaid, useRunWords, watchingSaid } from "../../api/routines";
import { Drawer } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cap } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { RoutineAutomationFacts } from "./RoutineAutomationFacts";
import { LIST } from "./RoutineRows";
import { READS_NOTHING, type RunRow, howOften, plainLine } from "./routine-words";
import { RunMark } from "./RunMark";

import { WorthLine } from "../approvals";
import { Facts } from "../person";

/** Why a change can't be made now. */
const OFFLINE = "Atlas hasn't answered yet. Try again when it's back.";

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
            : [{ term: "Ends", value: endsSaid(r.endsAt, r.timezone) ?? "When you stop it" }]),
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
