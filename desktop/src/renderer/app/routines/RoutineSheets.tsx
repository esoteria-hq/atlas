// A routine's panel with each of its runs.
import { useState } from "react";
import { type ConnectFirst, ConnectToRun } from "./ConnectToRun";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { cn } from "../../lib/utils";
import { WebhookSetup } from "./WebhookSetup";
import { useNavigator } from "../../store/nav";
import { openPiece } from "../make";
import {
  ENDED_WORDS,
  type Routine,
  endsSaid,
  routineLinkedCanvases,
  useRunWords,
  watchingSaid,
} from "../../api/routines";
import { Modal } from "../../components/modal";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cap } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { RoutineAutomationFacts } from "./RoutineAutomationFacts";
import { rhythmOf, saidRhythm } from "./rhythm";
import { RhythmMark } from "./RhythmMark";
import { LIST } from "./RoutineRows";
import {
  READS_NOTHING,
  type RunRow,
  howOften,
  plainLine,
  runCountWords,
  stopReasonLabel,
} from "./routine-words";
import { RunMark } from "./RunMark";

import { WorthLine } from "../approvals";
import { Facts } from "../person";
import { FIELD_LOOK } from "../../components/ui/field";

const OFFLINE = "Atlas hasn't answered yet. Try again when it's back.";

export interface RunReview {
  id: string;
  tab?: string;
}

export function RoutineRuns({
  r,
  rows,
  older,
  unread,
  next,
  onClose,
  onDraft,
  onPause,
  onMute,
  onRun,
  onDryRun,
  onResetMemory,
  onSaveInstruction,
  onEdit,
  onDelete,
  onStop,
  reviewOf,
  nothingToRun,
  connectToRun,
}: {
  r: Routine;
  rows: readonly RunRow[];
  /** The read of the runs the list left out. */
  older: { reading: boolean; failed: boolean; retry: () => void };
  unread: boolean;
  next: string | null;
  onClose: () => void;
  onDraft: () => void;
  onPause: () => void;
  onMute?: (() => void) | undefined;
  onRun: () => void;
  onDryRun?: (() => void) | undefined;
  onResetMemory?: (() => void) | undefined;
  onSaveInstruction?: ((instruction: string) => Promise<string | null>) | undefined;
  onEdit: () => void;
  onDelete: () => void;
  onStop?: (() => void) | undefined;
  reviewOf?: ((taskId: string) => RunReview | undefined) | undefined;
  nothingToRun?: string | undefined;
  connectToRun?: ConnectFirst | undefined;
}) {
  const navigator = useNavigator();
  const offline = useOffline();
  const skippedCount = r.runs.filter(
    (run) => run.status === "skipped" && run.skip.reason !== "off",
  ).length;
  const [editingInstruction, setEditingInstruction] = useState(false);
  const [draftInstruction, setDraftInstruction] = useState(r.editing?.instruction ?? "");
  const [savingInstruction, setSavingInstruction] = useState(false);
  const [instructionProblem, setInstructionProblem] = useState<string | null>(null);
  const saveInstruction = async () => {
    if (!onSaveInstruction || !draftInstruction.trim() || savingInstruction) return;
    setSavingInstruction(true);
    setInstructionProblem(null);
    const problem = await onSaveInstruction(draftInstruction.trim());
    setSavingInstruction(false);
    if (problem) setInstructionProblem(problem);
    else setEditingInstruction(false);
  };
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
  const schedule = r.schedule;
  const rhythm = rhythmOf(schedule?.trigger) ?? saidRhythm(r.cadence);
  const triggerKind = schedule?.trigger?.kind;
  const showEnds = !r.builtIn && triggerKind !== "once";
  const ends = endsSaid(schedule?.endsAt, schedule?.timezone);
  const endsValue = ends ?? "When you stop it";
  const ended = schedule?.ended;
  const modeValue = ended ? ENDED_WORDS[ended].line : cap(READS_NOTHING);
  const pauseReason = !r.on && !ended ? stopReasonLabel(r.stopReason, r.stopNote) : null;
  const counts = runCountWords(r);
  const watching = watchingSaid(schedule?.trigger);
  const checkScript =
    r.checkScript ??
    (schedule?.trigger?.kind === "schedule" ? (schedule.trigger.check_script ?? null) : null);
  return (
    <Modal
      title={r.name}
      onClose={onClose}
      foot={
        <RunsKeys
          r={r}
          onEdit={onEdit}
          onDraft={onDraft}
          onPause={onPause}
          onMute={onMute}
          onRun={onRun}
          onDryRun={onDryRun}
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
      {routineLinkedCanvases(r).length > 0 && (
        <section aria-label="Linked Canvases" className="flex flex-col gap-2">
          <h3 className="m-0 text-meta font-medium text-ink-2">Linked Canvases</h3>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
            {routineLinkedCanvases(r).map((canvas) => (
              <li
                key={canvas.canvasId}
                className="flex items-center justify-between gap-2 rounded-inset bg-well px-3 py-1.5 text-meta"
              >
                <span className="flex min-w-0 items-center gap-1.5 text-ink">
                  <Icon name="dashboard" size="xs" />
                  <span className="truncate">{canvas.title}</span>
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="quiet"
                  onClick={() => openPiece(navigator, `of:${canvas.canvasId}`)}
                >
                  Open in Make
                </Button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <Facts
        facts={[
          {
            term: "How often",
            value: (
              <span className="flex items-center gap-3">
                {howOften(r)}
                <span className="-my-2">
                  <RhythmMark of={rhythm} />
                </span>
              </span>
            ),
          },
          ...(r.on && next ? [{ term: "Next", value: cap(next) }] : []),
          ...(showEnds ? [{ term: "Ends", value: endsValue }] : []),
          ...(r.on ? [] : [{ term: "Mode", value: modeValue }]),
          ...(pauseReason ? [{ term: "Reason", value: pauseReason }] : []),
        ]}
      />
      <details className="group text-meta">
        <summary className="cursor-pointer list-none text-ink-3 hover:text-ink [&::-webkit-details-marker]:hidden">
          <Icon name="chev" size="xs" className="mr-1 inline group-open:rotate-90" />
          How it runs
        </summary>
        <div className="flex flex-col gap-2 pt-2">
          <Facts
            facts={[
              { term: "Memory", value: "Remembers previous work automatically" },
              {
                term: "Delivery",
                value: r.muted
                  ? "Muted: runs silently; errors and approvals still alert you"
                  : "What it finds comes to you; a run with nothing new stays here quietly",
              },
              ...(checkScript
                ? [
                    {
                      term: "Pre-check script",
                      value: "Runs before waking the model; empty output skips the run at no cost",
                    },
                  ]
                : []),
              ...(watching
                ? [
                    {
                      term: "Watches",
                      value: `${watching.replace(/^watching /, "")}; an unchanged one costs nothing`,
                    },
                  ]
                : []),
            ]}
          />
          {!r.builtIn && onResetMemory && (
            <div>
              <Button
                size="sm"
                variant="quiet"
                disabled={offline}
                title={offline ? OFFLINE : undefined}
                onClick={onResetMemory}
              >
                Reset memory
              </Button>
            </div>
          )}
        </div>
      </details>
      {!r.builtIn && r.editing?.instruction && (
        <details className="group text-meta">
          <summary className="cursor-pointer list-none text-ink-3 hover:text-ink [&::-webkit-details-marker]:hidden">
            <Icon name="chev" size="xs" className="mr-1 inline group-open:rotate-90" />
            Instruction
          </summary>
          <div className="flex flex-col gap-2 pt-2">
            {editingInstruction ? (
              <>
                <textarea
                  data-raw="field"
                  aria-label="Routine instruction"
                  rows={5}
                  value={draftInstruction}
                  onChange={(event) => setDraftInstruction(event.target.value)}
                  className={`${FIELD_LOOK} w-full resize-y px-3 py-2 font-mono text-faint`}
                />
                {instructionProblem && (
                  <p role="alert" className="m-0 text-faint font-medium text-ink-2">
                    {instructionProblem}
                  </p>
                )}
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={offline || savingInstruction || !draftInstruction.trim()}
                    onClick={() => void saveInstruction()}
                  >
                    {savingInstruction ? "Saving…" : "Save instruction"}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={savingInstruction}
                    onClick={() => {
                      setEditingInstruction(false);
                      setDraftInstruction(r.editing?.instruction ?? "");
                      setInstructionProblem(null);
                    }}
                  >
                    Cancel
                  </Button>
                </div>
              </>
            ) : (
              <>
                <p className="m-0 rounded-lg border border-hair bg-paper-2 p-2.5 text-faint whitespace-pre-wrap text-ink-2">
                  {r.editing.instruction}
                </p>
                {onSaveInstruction && (
                  <div>
                    <Button
                      size="sm"
                      variant="quiet"
                      disabled={offline}
                      onClick={() => {
                        setDraftInstruction(r.editing?.instruction ?? "");
                        setEditingInstruction(true);
                      }}
                    >
                      Edit instruction
                    </Button>
                  </div>
                )}
              </>
            )}
          </div>
        </details>
      )}
      <RoutineAutomationFacts r={r} />
      {r.schedule?.trigger?.kind === "event" && r.schedule.trigger.source === "custom.webhook" && (
        <WebhookSetup key={r.id} routineId={r.id} enabled={r.on} />
      )}
      {Array.isArray(r.editing?.memory?.progress?.pending_items) &&
        r.editing.memory.progress.pending_items.length > 0 && (
          <p className="m-0 text-meta text-ink-2">
            Unfinished work: {r.editing.memory.progress.pending_items.map(String).join(", ")}
          </p>
        )}
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="label m-0">Recent runs</h3>
        <div className="flex items-baseline gap-2">
          {counts && <span className="text-faint text-ink-3">{counts}</span>}
          {skippedCount > 0 && (
            <span className="text-faint font-medium text-ink-2">
              {skippedCount} skipped {skippedCount === 1 ? "run" : "runs"}
            </span>
          )}
        </div>
      </div>
      <ul aria-label="Recent runs" className={LIST}>
        {(rows.length ? rows : [none]).map((run) => {
          const review = run.taskId ? reviewOf?.(run.taskId) : undefined;
          const docId = run.documentId;
          return (
            <RunLine
              key={`${run.at}:${run.taskId ?? run.outcome}`}
              routineId={r.id}
              run={run}
              review={review}
              onReview={review && (() => navigator.go("approvals", review))}
              onDocument={docId ? () => navigator.go("documents", { id: docId }) : undefined}
            />
          );
        })}
      </ul>
      {older.reading && (
        <p role="status" className="m-0 text-faint text-ink-3">
          Reading its earlier runs.
        </p>
      )}
      {older.failed && (
        <p role="alert" className="m-0 flex items-center gap-2 text-faint text-ink-3">
          Atlas couldn&apos;t read its earlier runs.
          <Button size="sm" variant="ghost" onClick={older.retry}>
            Try again
          </Button>
        </p>
      )}
    </Modal>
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
  review?: RunReview | undefined;
  onReview?: (() => void) | undefined;
  onDocument?: (() => void) | undefined;
}) {
  const [open, setOpen] = useState(false);
  const whole = useRunWords(routineId, run, open);
  const line = plainLine(run.text);
  const cut =
    run.cut || run.text.length > CUT_CHARS || run.text.split("\n").filter(Boolean).length > 2;
  const head = (
    <>
      <RunMark
        state={
          review
            ? "waiting"
            : run.failed
              ? "failed"
              : run.skipped
                ? "skipped"
                : run.found
                  ? "found"
                  : "quiet"
        }
      />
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
  onMute,
  onRun,
  onDryRun,
  onDelete,
  onStop,
  nothingToRun,
}: {
  r: Routine;
  onEdit: () => void;
  onDraft: () => void;
  onPause: () => void;
  onMute?: (() => void) | undefined;
  onRun: () => void;
  onDryRun?: (() => void) | undefined;
  onDelete: () => void;
  onStop?: (() => void) | undefined;
  nothingToRun?: string | undefined;
}) {
  const offline = useOffline();
  const why = offline ? OFFLINE : undefined;
  return (
    <>
      {!r.on && !r.schedule?.ended ? (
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
          className="order-last"
          disabled={offline || r.running}
          aria-busy={r.running || undefined}
          title={why}
          onClick={onRun}
        >
          <Icon name={r.running ? "clock" : "play"} size="s" />
          {r.running ? "Running now" : "Run it now"}
        </Button>
      ) : null}
      {!r.builtIn && !r.schedule?.ended && onDryRun && (
        <Button variant="quiet" disabled={offline || r.running} title={why} onClick={onDryRun}>
          Dry run
        </Button>
      )}
      {!r.builtIn && (
        <Button variant="quiet" disabled={offline} title={why} onClick={onEdit}>
          <Icon name="pen" size="s" />
          Edit
        </Button>
      )}
      {r.on && onMute && (
        <Button variant="quiet" disabled={offline} title={why} onClick={onMute}>
          {r.muted ? "Unmute" : "Mute"}
        </Button>
      )}
      {r.on && (
        <Button variant="quiet" disabled={offline} title={why} onClick={onPause}>
          Pause
        </Button>
      )}
      {onStop &&
        r.schedule?.automation &&
        ["active", "paused"].includes(r.schedule.automation.state) && (
          <Button variant="deny" disabled={offline} title={why} onClick={onStop}>
            Stop this goal
          </Button>
        )}
      {!r.builtIn && (
        <Button
          variant="deny"
          size="icon"
          className="order-first mr-auto"
          aria-label="Delete"
          disabled={offline}
          title={why ?? "Delete"}
          onClick={onDelete}
        >
          <Icon name="trash" size="s" />
        </Button>
      )}
    </>
  );
}
