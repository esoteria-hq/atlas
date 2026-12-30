// Two amounts a card already states, drawn to scale: how far along its pipeline a deal moves, and
// how much of a balance a yes would spend. The words beside them say the same, so both are only
// seen.
import { type KeyboardEvent, useRef } from "react";
import { usePutBack } from "../../lib/use-put-back";
import { cn } from "../../lib/utils";
import { Progress } from "../../components/progress";

/** A pipeline as a row of steps: those the deal has passed in grey, those this yes takes it through
 * in ink. With `onPick` the deal is walked along it: pressed to a step, dragged over them, or by
 * the arrows. Draws nothing when either stage isn't one of `stages`. */
export function StageTrack({
  stages,
  from,
  to,
  onPick,
  under = null,
  onOver,
}: {
  stages: readonly string[];
  from: string;
  to: string;
  onPick?: ((stage: string) => void) | undefined;
  /** The step the hand is over, and hearing of it, so its name is read before it is pressed. */
  under?: string | null | undefined;
  onOver?: ((stage: string | null) => void) | undefined;
}) {
  const track = useRef<HTMLSpanElement>(null);
  const back = usePutBack({ now: to, put: (was) => onPick?.(was) });
  const was = stages.indexOf(from);
  const now = stages.indexOf(to);
  if (stages.length < 2 || was < 0 || now < 0) return null;
  const [low, high] = [Math.min(was, now), Math.max(was, now)];
  const stageAt = (x: number) => {
    const box = track.current?.getBoundingClientRect();
    const at = box?.width ? Math.floor(((x - box.left) / box.width) * stages.length) : now;
    return Math.min(stages.length - 1, Math.max(0, at));
  };
  const pick = (at: number) => {
    const stage = stages[at];
    if (stage !== undefined && at !== now) onPick?.(stage);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (back.onEscape(event)) return;
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    const at = {
      ArrowRight: now + 1,
      ArrowUp: now + 1,
      ArrowLeft: now - 1,
      ArrowDown: now - 1,
      Home: 0,
      End: stages.length - 1,
    }[event.key];
    if (at === undefined) return;
    event.preventDefault();
    event.stopPropagation();
    pick(at);
  };
  const steps = stages.map((stage, at) => (
    <i
      key={stage}
      title={onPick ? undefined : stage}
      className={cn(
        "h-1.5 flex-1 rounded-full transition-[background-color,scale] duration-150 ease-paper motion-reduce:transition-none",
        at <= low ? "bg-ink-4" : at <= high ? "bg-ink" : "bg-paper-3",
        at === now && onPick && "stage-now bg-ink",
        under === stage && "scale-y-[1.7]",
      )}
    />
  ));
  if (!onPick)
    return (
      <span aria-hidden="true" data-stage-track="" className="flex w-full max-w-[520px] gap-1">
        {steps}
      </span>
    );
  return (
    <span
      ref={track}
      data-stage-track=""
      role="slider"
      tabIndex={0}
      aria-label="Stage"
      aria-valuemin={1}
      aria-valuemax={stages.length}
      aria-valuenow={now + 1}
      aria-valuetext={to}
      onFocus={back.onFocus}
      onKeyDown={onKeyDown}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        back.takeUp();
        event.currentTarget.setPointerCapture?.(event.pointerId);
        pick(stageAt(event.clientX));
      }}
      onPointerMove={(event) => {
        const at = stageAt(event.clientX);
        onOver?.(stages[at] ?? null);
        if (back.sliding) pick(at);
      }}
      onPointerLeave={() => onOver?.(null)}
      className="flex h-5 w-full max-w-[520px] cursor-pointer touch-none items-center gap-1 rounded-[6px] outline-offset-2 select-none focus-visible:outline-2 focus-visible:outline-ink"
    >
      {steps}
    </span>
  );
}

/** What a yes spends, out of what is left. */
export function SpendMeter({ spends, left }: { spends: number; left: number | null }) {
  if (left === null || left <= 0) return null;
  const share = Math.min(1, spends / left);
  return (
    <span aria-hidden="true" data-spend-meter="" className="block w-full max-w-[440px]">
      <Progress share={share} />
    </span>
  );
}
