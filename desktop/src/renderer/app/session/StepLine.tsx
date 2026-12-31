// Chat activity: thinking time and expandable tool steps, how many are done and how long they took.
import { useEffect, useState } from "react";
import { Icon } from "../../components/icon";
import { WorkMark } from "./WorkMark";
import { cn } from "../../lib/utils";
import type { StepState, StepView } from "./steps";
import { every } from "../../lib/timers";

const LOOKS: Record<
  StepState,
  { line: "dots" | "check" | "cross" | null; list: "ring" | "check" | "cross"; said: string }
> = {
  now: { line: "dots", list: "ring", said: "running" },
  done: { line: "check", list: "check", said: "done" },
  failed: { line: "cross", list: "cross", said: "failed" },
  unfinished: { line: null, list: "ring", said: "unfinished" },
};

export function StepLine({ steps }: { steps: StepView[] }) {
  const [open, setOpen] = useState(false);
  const began = useBegan(steps);
  const finishedSteps = steps.filter((step) => step.state !== "now");
  const head =
    steps.find((step) => step.state === "now") ??
    finishedSteps.filter((step) => !step.chore).at(-1) ??
    finishedSteps.at(-1) ??
    steps[0];
  if (!head) return null;
  const finished = steps.filter((step) => step.state !== "now").length;
  const working = steps.some((step) => step.state === "now");
  const headLine = (
    <>
      <span aria-hidden="true" className="grid size-[18px] flex-none place-items-center">
        {(LOOKS[head.state].line === "dots" || LOOKS[head.state].line === "check") && (
          <WorkMark done={finishedSteps.length} working={head.state === "now"} />
        )}
        {LOOKS[head.state].line === "cross" && <Cross />}
      </span>
      <StepWords step={head} className="truncate" />
    </>
  );

  if (steps.length === 1) {
    return (
      <div role="group" aria-label="Atlas's steps" className="flex min-w-0 flex-col">
        <div className="flex min-w-0 items-center gap-2 text-meta text-ink-3">{headLine}</div>
      </div>
    );
  }
  return (
    <div role="group" aria-label="Atlas's steps" className="flex min-w-0 flex-col">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex max-w-full min-w-0 items-center gap-2 self-start rounded-[6px] py-0.5 pr-1.5 text-left text-meta text-ink-3 hover:text-ink active:scale-[0.97]"
      >
        {headLine}
        <StepCount done={finished} working={working} began={began} ended={lastAt(steps)} />
        <Icon name={open ? "down" : "chev"} size="xs" />
      </button>
      {open && (
        <ol className="mt-1.5 mb-0.5 ml-[8.5px] flex list-none flex-col gap-2 border-l border-hair pl-4">
          {steps.map((step) => (
            <li
              key={step.key}
              className={cn(
                "flex items-center gap-2 text-[0.78125rem] text-ink-3",
                step.state === "done" && "text-ink-2",
                step.state === "now" && "text-ink",
              )}
            >
              <span aria-hidden="true" className="grid size-[18px] flex-none place-items-center">
                {LOOKS[step.state].list === "check" ? (
                  <Check />
                ) : LOOKS[step.state].list === "cross" ? (
                  <Cross />
                ) : (
                  <span className="size-[15px] rounded-full shadow-[inset_0_0_0_1.2px_var(--color-ink-4)]" />
                )}
              </span>
              <StepWords step={step} />
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function ThinkingFor({ since }: { since: number }) {
  const now = useNow(true);
  const said = lasted((now - since) / 1_000);
  return said && <span className="flex-none text-faint text-ink-3">{` · ${said}`}</span>;
}

function StepCount({
  done,
  working,
  began,
  ended,
}: {
  done: number;
  working: boolean;
  began: number | null;
  ended: number | null;
}) {
  const now = useNow(working);
  const until = working ? now / 1_000 : ended;
  const said = began !== null && until !== null ? lasted(until - began) : null;
  const steps = `${done} ${done === 1 ? "step" : "steps"}${working ? " done" : ""}`;
  return (
    <small className="flex-none text-faint text-ink-3">{said ? `${steps} · ${said}` : steps}</small>
  );
}

/** A length of time once it is long enough to notice: "40 s", "2 min"; null under 5 seconds. */
export function lasted(seconds: number): string | null {
  const whole = Math.floor(seconds);
  if (whole < 5) return null;
  return whole < 60 ? `${whole} s` : `${Math.floor(whole / 60)} min`;
}

function useNow(ticking: boolean): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!ticking) return;
    return every(1_000, () => setNow(Date.now()));
  }, [ticking]);
  return now;
}

function useBegan(steps: StepView[]): number | null {
  const first = stampsOf(steps).reduce<number | null>(
    (earliest, at) => (earliest === null || at < earliest ? at : earliest),
    null,
  );
  const [began, setBegan] = useState(first);
  if (first !== null && (began === null || first < began)) setBegan(first);
  return began === null || (first !== null && first < began) ? first : began;
}

function lastAt(steps: StepView[]): number | null {
  const stamped = stampsOf(steps);
  return stamped.length ? Math.max(...stamped) : null;
}

const stampsOf = (steps: StepView[]) =>
  steps.flatMap((step) => (typeof step.at === "number" ? [step.at] : []));

function Check() {
  return (
    <span
      aria-hidden="true"
      data-mark="done"
      className="grid size-[15px] flex-none place-items-center text-ink"
    >
      <Icon name="check" size="xs" />
    </span>
  );
}

function Cross() {
  return (
    <span
      aria-hidden="true"
      data-mark="failed"
      className="grid size-[15px] flex-none place-items-center rounded-full text-ink-3 shadow-[inset_0_0_0_1.2px_var(--color-ink-4)]"
    >
      <Icon name="x" size="xs" />
    </span>
  );
}

function StepWords({ step, className }: { step: StepView; className?: string }) {
  return (
    <>
      <span className={cn("min-w-0", step.state === "now" && "working", className)}>
        {step.text}
      </span>
      {step.thinkingSince !== undefined && <ThinkingFor since={step.thinkingSince} />}
      {step.wait && (
        // The leading space only parts the words for a screen reader; the line's gap shows it.
        <span className={cn("min-w-0 text-work", className)}>{` · ${step.wait}`}</span>
      )}
      <span className="sr-only">({LOOKS[step.state].said})</span>
    </>
  );
}
