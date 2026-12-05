// The start chips: on a full page, one line of starts directly under the box, `All N` last.
import { useRef } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useFitting } from "../../lib/use-fitting";
import { cn } from "../../lib/utils";
import { useShorterThan } from "../../lib/use-window-height";
import { type Area, type ListedStarter, starterMark } from "./areas";
import { allOf } from "./work-words";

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
  starters: readonly ListedStarter[];
  listed: number;
  waits: boolean;
  onPress: (starter: ListedStarter) => void;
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
