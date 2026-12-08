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

const OFFLINE = "Atlas hasn't answered yet. Try again when it's back.";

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
            : [{ term: "Ends", value: endsSaid(r.endsAt, r.timezone) ?? "When you stop it" }]),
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
              document={
                run.documentId
                  ? {
                      label: r.builtIn ? "Open the brief" : "Open the report",
                      open: () => navigator.go("documents", { id: run.documentId }),
                    }
                  : undefined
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
  document,
}: {
  routineId: string;
  run: RunRow;
  review?: RunReview;
  onReview?: () => void;
  document?: { label: string; open: () => void };
}) {
  const [open, setOpen] = useState(false);
  const whole = useRunWords(routineId, run, open);
  const line = plainLine(run.text);
  const cut =
    run.cut || run.text.length > CUT_CHARS || run.text.split("\n").filter(Boolean).length > 2;
  const head = (
    <>
      <RunMark state={review ? "waiting" : run.found ? "found" : "quiet"} />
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
      {((review && onReview) || document) && (
        <div className="flex flex-col items-end gap-1.5">
          {review && onReview && (
            <Button size="sm" variant="primary" title="Opens it on Needs you" onClick={onReview}>
              Review
            </Button>
          )}
          {document && (
            <Button size="sm" onClick={document.open}>
              {document.label}
            </Button>
          )}
        </div>
      )}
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
