// The rail's Work row: a press opens Work; the arrow at its end opens the areas in a menu beside
// the rail, so the rows and chats under it never shift.
import { Icon } from "../../components/icon";
import { useStore } from "@nanostores/react";
import { useId, useState } from "react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { needYou } from "../connectors/connector-words";
import { useReadPageAhead } from "../page-reads";
import { isAreaId, useAreaNeeds } from "../work";
import { type Section, WORK, WORK_PAGE } from "./nav";
import { MenuChoice } from "./RailMenus";
import { RailButton, RailCount, railPlace } from "./RailRow";

export function RailWork({
  here,
  folded,
}: {
  /** The window is on Work or one of its areas' pages. */
  here: boolean;
  folded: boolean;
}) {
  const navigator = useNavigator();
  const readAhead = useReadPageAhead();
  const needsIn = useAreaNeeds();
  const [open, setOpen] = useState(false);
  const [{ keyRef, choose, onCloseAutoFocus }] = useState(() => new MenuChoice());
  const stopped = (section: Section) =>
    isAreaId(section) && needsIn(section).some((need) => need.stops);

  return (
    <DropdownMenu open={open} onOpenChange={setOpen} modal={false}>
      <div className="relative">
        <RailButton
          label={WORK_PAGE.label}
          here={here}
          folded={folded}
          stopped={WORK.some(({ section }) => stopped(section))}
          onAhead={() => readAhead(WORK_PAGE.section)}
          onClick={() => navigator.go(WORK_PAGE.section)}
          onKeyDown={(event) => {
            if (event.key !== "ArrowRight") return;
            event.preventDefault();
            setOpen(true);
          }}
        >
          <Icon name={WORK_PAGE.icon} />
        </RailButton>
        {/* Folded, the row is its icon alone: its right arrow key opens the areas. */}
        <span
          className={cn("absolute top-1/2 right-2 z-2 flex -translate-y-1/2", folded && "sr-only")}
        >
          <DropdownMenuTrigger asChild>
            <Button
              ref={keyRef}
              variant="ghost"
              size="icon-xs"
              aria-label="Work areas"
              title="Work areas"
              tabIndex={folded ? -1 : undefined}
            >
              <Icon name="chev" size="xs" />
            </Button>
          </DropdownMenuTrigger>
        </span>
      </div>
      <DropdownMenuContent
        look="rail"
        side="right"
        align="start"
        aria-label="Work areas"
        aria-labelledby={undefined}
        className="w-[220px]"
        onCloseAutoFocus={onCloseAutoFocus}
      >
        <WorkItems choose={choose} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Drawn only while the Work menu is open, so a page change redraws the menu only then. */
function WorkItems({ choose }: { choose: (go: () => void) => void }) {
  const navigator = useNavigator();
  const { lit } = railPlace(useStore(navigator.$nav));
  const readAhead = useReadPageAhead();
  const needsIn = useAreaNeeds();
  const stoppedId = useId();
  return (
    <>
      <DropdownMenuItem
        aria-current={lit === WORK_PAGE.section ? "page" : undefined}
        onPointerEnter={() => readAhead(WORK_PAGE.section)}
        onFocus={() => readAhead(WORK_PAGE.section)}
        onSelect={() => choose(() => navigator.go(WORK_PAGE.section))}
      >
        <Icon name={WORK_PAGE.icon} size="s" />
        <span className="min-w-0 flex-1 truncate">All work</span>
      </DropdownMenuItem>
      <DropdownMenuSeparator />
      {WORK.map((area) => {
        const waiting = isAreaId(area.section) ? needsIn(area.section) : [];
        const count = waiting.length;
        const stops = waiting.some((need) => need.stops);
        const now = waiting.some((need) => need.when === "now");
        return (
          <DropdownMenuItem
            key={area.section}
            aria-label={count ? `${area.label}, ${needYou(count)}` : undefined}
            aria-current={lit === area.section ? "page" : undefined}
            aria-describedby={stops ? stoppedId : undefined}
            onPointerEnter={() => readAhead(area.section)}
            onFocus={() => readAhead(area.section)}
            onSelect={() => choose(() => navigator.go(area.section))}
          >
            <Icon name={area.icon} size="s" />
            <span className="min-w-0 flex-1 truncate">{area.label}</span>
            {count > 0 && <RailCount tone={now ? "ink" : "grey"}>{count}</RailCount>}
          </DropdownMenuItem>
        );
      })}
      <span id={stoppedId} hidden>
        Atlas is stopped on something here
      </span>
    </>
  );
}
