// One start on an empty chat's page, and the grid they stand in.
import { type ComponentProps, useId } from "react";
import { Icon, type IconName } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { Plate } from "../../components/plate";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import "./start-tile.css";

export const START_GRID = "m-0 grid w-full list-none grid-cols-3 gap-3 p-0 max-[620px]:grid-cols-1";

/** One start, as a card on the table: its plate over its words. `fact`: the second line says
 * something of today's and is always drawn; any other explains the words, and comes under the hand.
 */
export function StartTile({
  icon,
  words,
  line,
  fact = false,
  waits = false,
  onPick,
}: {
  icon: IconName;
  words: string;
  line?: string;
  fact?: boolean;
  waits?: boolean;
  onPick: () => void;
}) {
  const described = useId();
  return (
    <>
      <button
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        aria-describedby={line ? described : undefined}
        aria-label={words}
        onClick={onPick}
        data-light={lightOfIcon(icon)}
        className="start-tile leaf group rounded-paper-2"
      >
        <Plate icon={icon} size="m" tone={waits ? "ink" : "paper"} />
        <span aria-hidden="true" className="start-tile-goes">
          <Icon name="up" size="s" />
        </span>
        <span className="flex w-full min-w-0 flex-col">
          <span className="line-clamp-2 text-body leading-5 font-medium text-ink">{words}</span>
          {line &&
            (fact ? (
              <span className="truncate text-faint leading-[18px] text-ink-3 max-[900px]:hidden">
                {line}
              </span>
            ) : (
              <span className="start-tile-line">
                <span className="min-h-0 overflow-hidden">
                  <span className="line-clamp-2 text-faint leading-[18px] text-ink-3">{line}</span>
                </span>
              </span>
            ))}
        </span>
      </button>
      {line && (
        <span id={described} hidden>
          {line}
        </span>
      )}
    </>
  );
}

/** The starts side by side: one Tab stop, the arrows going from each to the next. */
export function StartTiles({ children, ...named }: ComponentProps<"ul">) {
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLUListElement>({ columns: true });
  return (
    <ul {...named} ref={ref} onKeyDown={onKeyDown} onFocus={onFocus} className={START_GRID}>
      {children}
    </ul>
  );
}
