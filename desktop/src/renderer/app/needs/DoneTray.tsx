// What Atlas finished, day by day, along one lane: each opens its record in Activity.
import { useTrail, type TrailEntry } from "../../api/trail";
import { lightOfIcon } from "../../components/icon-light";
import { Plate } from "../../components/plate";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { Button } from "../../components/ui/button";
import { Walk, WalkGroup } from "../../components/walk";
import { useRepZone } from "../../api/settings";
import { useTodayActivity, wasHandled } from "../../api/today-activity";
import { clockIn, dayKeyIn, dayLabelOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { iconOf } from "../trail";

export function DoneTray() {
  const navigator = useNavigator();
  // Read as far back as today goes: what the tab counts is all here.
  useTodayActivity();
  const records = (useTrail().data?.pages ?? [])
    .flatMap((page) => page.records)
    .filter((record) => !!record.at && wasHandled(record));
  const zone = useRepZone();
  const today = dayKeyIn(useMinute(), zone);
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLElement>({ fromRest: true, columns: true });
  if (!records.length)
    return (
      <section
        aria-label="Done"
        className="flex flex-1 flex-col items-center justify-center gap-4 text-center"
      >
        <Plate icon="yes" size="xl" />
        <p className="m-0 text-body text-ink-2">Nothing finished yet today.</p>
        <Button variant="ghost" onClick={() => navigator.go("trail")}>
          All in Activity
        </Button>
      </section>
    );
  const days = new Map<string, TrailEntry[]>();
  for (const record of records) {
    const day = dayKeyIn(Date.parse(record.at ?? ""), zone);
    days.set(day, [...(days.get(day) ?? []), record]);
  }
  return (
    <Walk key="done" label="Done">
      <section
        ref={ref}
        onKeyDown={onKeyDown}
        onFocus={onFocus}
        aria-label="Done"
        className="contents"
      >
        {[...days].map(([day, done]) => (
          <WalkGroup
            key={day}
            name={day === today ? "Today" : dayLabelOf(day, today)}
            count={done.length}
            className="walk-rows done-rows"
          >
            <ul className="contents">
              {done.map((record) => (
                <DoneTile key={record.id} record={record} zone={zone} />
              ))}
            </ul>
          </WalkGroup>
        ))}
      </section>
      <div className="flex-none pt-11">
        <Button variant="quiet" onClick={() => navigator.go("trail")}>
          All in Activity
        </Button>
      </div>
    </Walk>
  );
}

function DoneTile({ record, zone }: { record: TrailEntry; zone: string | undefined }) {
  const navigator = useNavigator();
  const icon = iconOf(record);
  const onYes = record.flags?.out && !record.flags.wentWithoutCard;
  return (
    <li
      className="need-cell"
      data-walk-item={lightOfIcon(icon) ?? "lake"}
      data-walk-name={record.text}
    >
      <button
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        onClick={() => navigator.go("trail", { id: record.id })}
        data-light={lightOfIcon(icon) ?? "lake"}
        className="need-tile done-tile leaf group"
      >
        <span className="relative flex items-center gap-2.5">
          <Plate icon={icon} />
          <span className="text-meta text-ink-3">
            {record.at && clockIn(Date.parse(record.at), zone)}
          </span>
        </span>
        <span className="need-title">{record.text}</span>
        <span className="sr-only">{onYes ? "Sent on your yes" : "Done"}</span>
      </button>
    </li>
  );
}
