// Activity's lane: the days side by side, today first and the further along the further back, each
// with its rows in columns, the latest on top.
import { type ReactNode, useState } from "react";
import { useRepZone } from "../../api/settings";
import type { TrailEntry } from "../../api/trail";
import { DayLeaf } from "../../components/face";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Walk, WalkGroup } from "../../components/walk";
import { useWalkGrid } from "../../components/walk-grid";
import { dayNamed } from "../../lib/shelf-days";
import { dayKeyIn } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { BehindCell, TrailCell, TrailRows } from "./TrailCell";
import { type Day, daysOf } from "./trail-rows";
import "./trail.css";

export { rowId } from "./trail-rows";

export function TrailList({
  label,
  records,
  offline,
  finding,
  isOpen,
  canOpen,
  onOpen,
  onReach,
  children,
}: {
  label: string;
  records: readonly TrailEntry[];
  offline: boolean;
  finding: boolean;
  isOpen: (record: TrailEntry) => boolean;
  canOpen: (record: TrailEntry) => boolean;
  onOpen: (record: TrailEntry) => void;
  onReach: (record: TrailEntry) => void;
  /** Past the last day: the way further back. */
  children?: ReactNode;
}) {
  const now = useMinute();
  const zone = useRepZone();
  const days = daysOf(records, now, zone);
  const [unfolded, setUnfolded] = useState<ReadonlySet<string>>(new Set());
  const { ref, onKeyDown, onFocus } = useWalkGrid<HTMLDivElement>();
  const cell = (record: TrailEntry) => (
    <TrailCell
      key={record.id}
      record={record}
      offline={offline}
      open={isOpen(record)}
      canOpen={canOpen(record)}
      onOpen={() => onOpen(record)}
      onReach={() => onReach(record)}
    />
  );
  const drawn = ({ day, at, things, quiet }: Day) => {
    const forced = finding || quiet.some(isOpen);
    const shown = forced || unfolded.has(day);
    const fold = () => {
      const next = new Set(unfolded);
      if (unfolded.has(day)) next.delete(day);
      else next.add(day);
      setUnfolded(next);
    };
    const named = at === null ? null : dayNamed(dayKeyIn(at, zone), dayKeyIn(now, zone));
    return (
      <WalkGroup key={day} name={named?.label ?? day} lead={named && <DayLeaf {...named.leaf} />}>
        <TrailRows>
          {things.map(cell)}
          {quiet.length > 0 && <BehindCell records={quiet} shown={shown} onToggle={fold} />}
          {shown && quiet.map(cell)}
        </TrailRows>
      </WalkGroup>
    );
  };
  return (
    <Walk label={label} flat>
      <div ref={ref} onKeyDown={onKeyDown} onFocus={onFocus} className="contents">
        {days.map(drawn)}
      </div>
      {children}
    </Walk>
  );
}

export function TrailEmpty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div data-empty="" className="flex flex-col items-center gap-3 px-6 py-12 text-center">
      <Icon name="clock" size="xl" className="text-ink-3" />
      <b className="text-body font-normal text-ink-2">{title}</b>
      {children}
    </div>
  );
}

export function ShowEarlier({
  state,
  offline,
  onShow,
}: {
  state: "idle" | "reading" | "failed";
  offline: boolean;
  onShow: () => void;
}) {
  return (
    <div data-walk-item="" className="flex flex-none items-start pt-[52px]">
      <Button variant="quiet" disabled={state === "reading" || offline} onClick={onShow}>
        {state === "reading"
          ? "Reading further back."
          : state === "failed"
            ? "Atlas couldn't read further back; try again"
            : "Show earlier"}
      </Button>
    </div>
  );
}
