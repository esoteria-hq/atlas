// What a press on a run says: what it did, or what it will do and when, with its day and time to
// set in place. The strip shows each choice as it is made; nothing changes until it is saved.
import { type ReactNode, useState } from "react";
import type { Routine } from "../../api/routines";
import { Icon } from "../../components/icon";
import { Plate } from "../../components/plate";
import { Button } from "../../components/ui/button";
import { DateField } from "../../components/ui/date-field";
import { Popover, PopoverAnchor, PopoverContent } from "../../components/ui/popover";
import { TimeField } from "../../components/ui/time-field";
import { dayKeyIn } from "../../lib/time";
import { minutesOf, timeAt } from "../../lib/time-typed";
import { cn } from "../../lib/utils";
import { cap } from "../../lib/words";
import type { RunReview } from "./RoutineSheets";
import { timetableOf } from "./rhythm";
import { type Clock, type Stood, cronAt, onceAt, placeIn } from "./runs-ahead";
import { nextWhen, plainLine, runAt, runNowLabel, runOutcome, saidClock } from "./routine-words";
import { $noted, $pull } from "./week-lit";

const WEEK = [
  [1, "Monday"],
  [2, "Tuesday"],
  [3, "Wednesday"],
  [4, "Thursday"],
  [5, "Friday"],
  [6, "Saturday"],
  [0, "Sunday"],
] as const;

interface RunNoteProps {
  run: Stood;
  at: DOMRect;
  r: Routine;
  now: Date;
  zone: string | null | undefined;
  /** The clock it can be moved by; null for one that stays where it is. */
  clock: Clock | null;
  /** Only its time can be set, as the morning brief's. */
  timeOnly?: boolean;
  onMove: (clock: Clock) => void;
  onRun?: (() => void) | undefined;
  onEdit?: (() => void) | undefined;
  onRuns: () => void;
  review?: RunReview | undefined;
  onReview: (review: RunReview) => void;
  onDocument: (id: string) => void;
  onClose: () => void;
}

export function RunNote({ at, onClose, ...note }: RunNoteProps) {
  const { run } = note;
  const close = () => {
    if (!$pull.get()?.saving) $pull.set(null);
    $noted.set(null);
    onClose();
  };
  return (
    <Popover open onOpenChange={(open) => !open && close()}>
      <PopoverAnchor virtualRef={{ current: { getBoundingClientRect: () => at } }} />
      <PopoverContent
        aria-label={run.name}
        align="center"
        sideOffset={6}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          [...document.querySelectorAll<HTMLElement>("[data-run]")]
            .find((one) => one.dataset.run === run.key)
            ?.focus({ preventScroll: true });
        }}
        className="flex w-[312px] flex-col gap-3 p-4"
      >
        <Body {...note} close={close} />
      </PopoverContent>
    </Popover>
  );
}

function Body({
  run,
  r,
  now,
  zone,
  clock,
  timeOnly = false,
  onMove,
  onRun,
  onEdit,
  onRuns,
  review,
  onReview,
  onDocument,
  close,
}: Omit<RunNoteProps, "at" | "onClose"> & { close: () => void }) {
  const [set, setSet] = useState<Clock | null>(null);
  const ahead = run.kind === "ahead";
  const iso = new Date(run.at).toISOString();
  const did = run.run;
  const words =
    did && plainLine(did.status === "skipped" ? (did.said ?? "") : (did.output?.said ?? ""));
  const outcome = did ? runOutcome(did) : run.count ? `${run.count} runs` : "";
  const documentId = did?.refs?.documentId;
  const change = (next: Clock | null) => {
    if (!next) return;
    const same = JSON.stringify(next) === JSON.stringify(clock);
    setSet(same ? null : next);
    $pull.set(same ? null : { id: r.id, clock: next });
  };
  const then = (act: () => void) => () => {
    close();
    act();
  };
  return (
    <>
      <div className="flex items-center gap-3">
        <Plate icon={run.icon} light={run.light} />
        <div className="flex min-w-0 flex-col">
          <b className="truncate text-body font-medium text-ink">{run.name}</b>
          <span className="text-meta text-ink-3">
            {set
              ? saidClock(set, now, zone)
              : ahead
                ? cap(nextWhen(iso, now, zone))
                : runAt(iso, now, zone)}
          </span>
        </div>
      </div>
      {ahead ? (
        r.does && <p className="m-0 line-clamp-3 text-meta text-ink-2">{r.does}</p>
      ) : (
        <p className="m-0 line-clamp-4 text-meta text-ink-2">
          {outcome && <span className="font-medium text-ink">{outcome}</span>}
          {outcome && words && words !== outcome && <br />}
          {words !== outcome && words}
        </p>
      )}
      {ahead && clock && (
        <When clock={set ?? clock} timeOnly={timeOnly} now={now} zone={zone} onChange={change} />
      )}
      <div className="flex items-center gap-1.5">
        {set ? (
          <>
            <Button variant="ghost" size="sm" className="ml-auto" onClick={() => change(clock)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                onMove(set);
                close();
              }}
            >
              Save
            </Button>
          </>
        ) : (
          <Keys>
            {review && (
              <Button variant="primary" size="sm" onClick={then(() => onReview(review))}>
                Review
              </Button>
            )}
            {documentId && (
              <Button size="sm" onClick={then(() => onDocument(documentId))}>
                Open the brief
              </Button>
            )}
            {ahead && onRun && (
              <Button size="sm" aria-label={runNowLabel(r.name)} onClick={then(onRun)}>
                <Icon name="play" size="s" />
                Run now
              </Button>
            )}
            {ahead && onEdit && (
              <Button variant="ghost" size="sm" onClick={then(onEdit)}>
                Edit
              </Button>
            )}
            <Button variant="ghost" size="sm" className="ml-auto" onClick={then(onRuns)}>
              All runs
            </Button>
          </Keys>
        )}
      </div>
    </>
  );
}

const Keys = ({ children }: { children: ReactNode }) => <>{children}</>;

/** The days it runs and its time, each pressed or typed in place. */
function When({
  clock,
  timeOnly,
  now,
  zone,
  onChange,
}: {
  clock: Clock;
  timeOnly: boolean;
  now: Date;
  zone: string | null | undefined;
  onChange: (clock: Clock | null) => void;
}) {
  if (clock.kind === "once") {
    const { day, minute } = placeIn(clock.at, zone);
    const to = (day: string, minute: number) => {
      const at = onceAt(day, minute, zone);
      onChange(at > now.getTime() ? { kind: "once", at } : null);
    };
    return (
      <div className="flex gap-2">
        <DateField
          aria-label="Day"
          value={day}
          min={dayKeyIn(now, zone)}
          onChange={(next) => next && to(next, minute)}
          className="flex-1"
        />
        <TimeField
          aria-label="Time"
          value={timeAt(minute)}
          onChange={(time) => to(day, minutesOf(time))}
          className="w-[104px]"
        />
      </div>
    );
  }
  const table = timetableOf(clock.cron);
  if (!table) return null;
  const days = table.days;
  const minute = table.at[0] ?? 0;
  const to = (minute: number, days?: readonly number[]) => {
    const cron = cronAt(clock.cron, minute, days);
    onChange(cron ? { ...clock, cron } : null);
  };
  return (
    <div className="flex items-center gap-2">
      {days && !timeOnly && (
        <div role="group" aria-label="Days" className="flex flex-1 justify-between">
          {WEEK.map(([day, name]) => {
            const on = days.includes(day);
            const only = on && days.length === 1;
            return (
              <button
                key={day}
                type="button"
                data-raw="chip"
                aria-pressed={on}
                aria-label={name}
                aria-disabled={only || undefined}
                title={only ? "It runs on one day at least" : undefined}
                onClick={() =>
                  only || to(minute, on ? days.filter((one) => one !== day) : [...days, day])
                }
                className={cn(
                  "grid h-8 w-[23px] place-items-center rounded-[6px] text-faint font-medium transition-colors duration-[120ms]",
                  on ? "bg-ink text-paper-2" : "bg-paper-3 text-ink-3 hover:text-ink",
                )}
              >
                {name.charAt(0)}
              </button>
            );
          })}
        </div>
      )}
      <TimeField
        aria-label="Time"
        value={timeAt(minute)}
        onChange={(time) => to(minutesOf(time))}
        className={cn("w-[96px] flex-none", (!days || timeOnly) && "flex-1")}
      />
    </div>
  );
}
