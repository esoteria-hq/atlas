// The rail's Work row and the work areas under it. The row opens the Work page; the chevron beside
// it shows or hides the areas in place, kept as the user left them. Each area's row opens its page
// and carries what needs the user there, by the area page's own count, and the pause mark while
// Atlas is stopped there. With the areas hidden, the Work row reads as current on an area's page
// and wears the pause mark for them. The Right arrow on the Work row shows the areas and goes to
// the first; the Left arrow on an area comes back. Folded to icons, the areas stay as they were
// left and the chevron is not drawn.
import { useId, useRef } from "react";
import { flushSync } from "react-dom";
import { cn } from "../../lib/utils";
import { useWorkAreasShown } from "../../store/rail-fold";
import { useNavigator } from "../../store/nav";
import { useReadPageAhead } from "../page-reads";
import { isAreaId, useAreaNeeds } from "../work";
import { AREAS_GROUP, AREAS_KEY } from "../work/work-words";
import { type Section, WORK, WORK_PAGE } from "./nav";
import { RailIcon } from "./RailIcon";
import { RAIL_ROW, RailButton } from "./RailRow";

export function RailWork({
  lit,
  folded,
  rows,
}: {
  /** The page the rail lights. */
  lit: Section | null;
  folded: boolean;
  /** The rail's column of rows, for the areas' group. */
  rows: string;
}) {
  const navigator = useNavigator();
  const readAhead = useReadPageAhead();
  const needsIn = useAreaNeeds();
  const { shown, toggle } = useWorkAreasShown();
  const workRow = useRef<HTMLButtonElement>(null);
  const group = useRef<HTMLDivElement>(null);
  const groupId = useId();
  const waiting = (section: Section) => (isAreaId(section) ? needsIn(section) : []);
  const stopped = (section: Section) => waiting(section).some((need) => need.when === "now");
  const onArea = WORK.some(({ section }) => section === lit);
  const toAreas = () => {
    if (!shown) flushSync(toggle);
    group.current?.querySelector<HTMLButtonElement>("button")?.focus();
  };
  const row = (
    <RailButton
      ref={workRow}
      label={WORK_PAGE.label}
      here={lit === WORK_PAGE.section || (!shown && onArea)}
      folded={folded}
      stopped={!shown && WORK.some(({ section }) => stopped(section))}
      onClick={() => navigator.go(WORK_PAGE.section)}
      onAhead={() => readAhead(WORK_PAGE.section)}
      onKeyDown={(event) => {
        if (event.key !== "ArrowRight") return;
        event.preventDefault();
        toAreas();
      }}
    >
      <RailIcon name={WORK_PAGE.icon} />
    </RailButton>
  );
  return (
    <>
      {folded ? (
        row
      ) : (
        <div className="flex items-center gap-0.5">
          <div className="min-w-0 flex-1">{row}</div>
          <button
            data-raw="tab"
            type="button"
            aria-label={AREAS_KEY}
            aria-expanded={shown}
            aria-controls={shown ? groupId : undefined}
            title={AREAS_KEY}
            onClick={toggle}
            className={cn(
              "grid w-8 flex-none place-items-center rounded-[10px] text-ink-3 transition-colors duration-150 hover:bg-paper-3 hover:text-ink",
              RAIL_ROW,
            )}
          >
            <RailIcon
              name={shown ? "down" : "chev"}
              size="xs"
              className="size-3.5 [stroke-width:2]"
            />
          </button>
        </div>
      )}
      {shown && (
        <div
          ref={group}
          id={groupId}
          role="group"
          aria-label={AREAS_GROUP}
          className={cn(rows, !folded && "ml-[21px] border-l border-hair-2 pl-2")}
        >
          {WORK.map((area) => {
            const count = waiting(area.section).length;
            const stops = stopped(area.section);
            return (
              <RailButton
                key={area.section}
                label={area.label}
                here={lit === area.section}
                folded={folded}
                needs={count}
                badge={{ tone: stops ? "ink" : "grey" }}
                stopped={stops}
                onClick={() => navigator.go(area.section)}
                onAhead={() => readAhead(area.section)}
                onKeyDown={(event) => {
                  if (event.key !== "ArrowLeft") return;
                  event.preventDefault();
                  workRow.current?.focus();
                }}
              >
                <RailIcon name={area.icon} size="s" />
              </RailButton>
            );
          })}
        </div>
      )}
    </>
  );
}
