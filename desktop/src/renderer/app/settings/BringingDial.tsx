// How much Atlas brings the user on its own, as one thing to pull: less at the left, more at the
// right, and under it what that means in words. The dots are what would come: few and small when
// it is quiet, a crowd when it is eager.
import { useState } from "react";
import type { BringingLevel } from "../../api/bringing";
import { cn } from "../../lib/utils";
import { DotBar } from "../../components/dot-bar";
import { LIT } from "./settings-parts";

const LEVELS: readonly (readonly [level: BringingLevel, name: string, line: string])[] = [
  ["quiet", "Quiet", "Only what clearly needs you."],
  ["balanced", "Balanced", "What Atlas judges worth your time."],
  ["eager", "Eager", "Anything that might help."],
];

export function BringingDial({
  level,
  most,
  locked,
  onPull,
}: {
  level: BringingLevel;
  /** The most Atlas brings in a day. */
  most: number;
  locked: boolean;
  /** Settles once the choice is kept, or isn't. */
  onPull: (level: BringingLevel) => Promise<unknown>;
}) {
  const kept = Math.max(
    0,
    LEVELS.findIndex(([each]) => each === level),
  );
  // Where the hand has it, until it lets go and the choice is kept.
  const [pulled, setPulled] = useState<number | null>(null);
  const at = pulled ?? kept;
  const [, name = "", line = ""] = LEVELS[at] ?? [];
  const share = at / (LEVELS.length - 1);
  const letGo = () => {
    const next = pulled === null || locked ? undefined : LEVELS[pulled]?.[0];
    if (!next || next === level) setPulled(null);
    // It stays where the hand left it while the choice is kept, and goes back if it can't be.
    else void onPull(next).finally(() => setPulled(null));
  };
  return (
    <div data-ui-anchor="bringing-level" className={cn(LIT, "flex flex-col gap-5 px-6 pt-6 pb-5")}>
      <div className="flex flex-col gap-0.5">
        <b className="font-display text-page-narrow text-ink">{name}</b>
        <span className="text-body text-ink-2">
          {line} {/* How many a day is known only of the level that is kept. */}
          {at !== kept ? null : most === 0 ? "Nothing on its own." : `At most ${most} a day.`}
        </span>
      </div>
      <DotBar
        columns={61}
        rows={5}
        share={share}
        inkAt={(along, upTo) => (along <= upTo + 0.01 ? 0.92 : 0.16)}
        min={0}
        max={LEVELS.length - 1}
        step={1}
        value={at}
        disabled={locked}
        aria-label="How much Atlas brings"
        aria-valuetext={`${name}. ${line}`}
        onChange={(event) => setPulled(Number(event.currentTarget.value))}
        onPointerUp={letGo}
        onKeyUp={letGo}
        onBlur={letGo}
      />
      <div aria-hidden="true" className="flex justify-between text-meta text-ink-3">
        {LEVELS.map(([each, word], i) => (
          <span key={each} className={cn(i === at && "font-medium text-ink")}>
            {word}
          </span>
        ))}
      </div>
    </div>
  );
}
