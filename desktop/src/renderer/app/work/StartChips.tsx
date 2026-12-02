// The start chips (FIX-SPEC-AREAS A-R24): on a full page, one line of starts directly under the box,
// so the next thing to start is one look from arrival. No label. In `Start something`'s order
// (A-R12: pinned, new, used, table), only starters that can run, as many as fit one line and five
// at most; the last chip is `All N`, which takes focus to `Start something`. A chip does what its
// tile does (A-R11, S-6). A chip is the start's key at a smaller size (DESIGN-ROUND-START-TILES
// 2.3): the Button's `start` variant (chalk with no edge until touched, its title in ink, its glyph
// in the second ink; quiet's own hover), with the start's own glyph at 16 px. Not drawn on day one (the gallery is
// already under the box) or under 600 px of window height.
import { useRef } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useFitting } from "../../lib/use-fitting";
import { cn } from "../../lib/utils";
import { useShorterThan } from "../../lib/use-window-height";
import { type Area, type ListedStarter, starterMark } from "./areas";
import { allOf } from "./work-words";

/** The most chips before `All N`. */
export const MOST_CHIPS = 5;
/** Under this window height the row is not drawn. */
export const CHIPS_FROM_HEIGHT = 600;

export function StartChips({
  area,
  starters,
  listed,
  waits,
  onPress,
  onAll,
}: {
  area: Area;
  /** The area's starters in gallery order. */
  starters: readonly ListedStarter[];
  /** How many `Start something` lists: `All N`. */
  listed: number;
  /** Atlas can't be reached, or its model is off: a press does nothing. */
  waits: boolean;
  /** Does what the starter's tile does. */
  onPress: (starter: ListedStarter) => void;
  /** Takes focus to `Start something`. */
  onAll: () => void;
}) {
  const short = useShorterThan(CHIPS_FROM_HEIGHT);
  const line = useRef<HTMLDivElement>(null);
  const chips = starters.filter((one) => one.canRun).slice(0, MOST_CHIPS);
  const fit = useFitting(
    line,
    chips.length,
    "[data-start-chip]",
    chips.map((one) => one.title).join("\n"),
  );
  if (short || !chips.length) return null;
  return (
    <div data-start-chips="" className="flex min-w-0 items-center gap-2">
      <div
        ref={line}
        className="relative flex min-w-0 flex-1 flex-nowrap items-center gap-2 overflow-hidden"
      >
        {chips.map((one, i) => (
          <Button
            key={one.id}
            type="button"
            variant="start"
            size="sm"
            data-start-chip=""
            aria-disabled={waits || undefined}
            // A chip cut by the line's end keeps its room but is not seen or reached.
            inert={i >= fit}
            className={cn("flex-none", i >= fit && "invisible")}
            onClick={() => {
              if (!waits) onPress(one);
            }}
          >
            <Icon name={starterMark(area, one)} size="s" />
            {one.title}
          </Button>
        ))}
      </div>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        data-start-chips-all=""
        onClick={onAll}
        className="flex-none"
      >
        {allOf(listed)}
      </Button>
    </div>
  );
}
