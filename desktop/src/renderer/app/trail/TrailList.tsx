// Activity's list: each day grouped in a clean card, with Behind the scenes docked at the bottom.
import { type ReactNode, useId, useState } from "react";
import { useRepZone } from "../../api/settings";
import type { TrailRecord } from "../../api/trail";
import { isLong, KeepsPlace } from "../../components/long-list";
import { useRovingList } from "../../components/use-roving-list";
import { useMinute } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { FoldRow } from "../home";
import { TrailLong } from "./TrailLong";
import {
  BehindLine,
  CARD_ROWS,
  DAY_CARD,
  DayHead,
  daysOf,
  Row,
  type Weight,
  WroteHead,
} from "./trail-rows";

export { rowId } from "./trail-rows";

export function TrailList({
  records,
  offline,
  openRun,
  narrow,
  finding,
  showKindBadge = false,
  isOpen,
  canOpen,
  onOpen,
  onCloseRun,
  inView = null,
  children,
}: {
  records: readonly TrailRecord[];
  offline: boolean;
  openRun: string | null;
  narrow: boolean;
  finding: boolean;
  showKindBadge?: boolean;
  isOpen: (record: TrailRecord) => boolean;
  canOpen: (record: TrailRecord) => boolean;
  onOpen: (record: TrailRecord) => void;
  onCloseRun: () => void;
  inView?: string | null;
  children?: ReactNode;
}) {
  const now = useMinute();
  const row = (record: TrailRecord, weight: Weight) => (
    <Row
      key={record.id}
      record={record}
      weight={weight}
      offline={offline}
      runOpen={record.id === openRun}
      selected={isOpen(record)}
      narrow={narrow}
      showKindBadge={showKindBadge}
      canOpen={canOpen(record)}
      onOpen={() => onOpen(record)}
      onCloseRun={onCloseRun}
    />
  );
  const { ref: rowsRef, onKeyDown, onFocus } = useRovingList<HTMLElement>({ fromRest: true });
  const forceOpen = (quiet: readonly TrailRecord[]) =>
    finding || quiet.some((r) => isOpen(r) || r.id === openRun);
  const long = isLong(records.length);
  const days = daysOf(records, now, useRepZone());
  return (
    <KeepsPlace long={long}>
      {long ? (
        <div ref={rowsRef} onKeyDown={onKeyDown} onFocus={onFocus} className="min-w-0">
          <TrailLong days={days} row={row} forceOpen={forceOpen} inView={inView}>
            {children}
          </TrailLong>
        </div>
      ) : (
        <ol
          ref={rowsRef}
          onKeyDown={onKeyDown}
          onFocus={onFocus}
          className="m-0 flex min-w-0 list-none flex-col gap-6 p-0"
        >
          {days.map(({ day, acted, wrote, quiet }) => {
            const visible = acted.length > 0 || wrote.length > 0;
            return (
              <li key={day} className="flex flex-col gap-2">
                <div className="flex items-baseline justify-between gap-3 px-0.5">
                  <DayHead day={day} />
                  {wrote.length > 0 && <WroteHead />}
                </div>
                <div className={DAY_CARD}>
                  {visible && (
                    <ul className={CARD_ROWS}>
                      {acted.map((record) => row(record, "acted"))}
                      {wrote.map((record) => row(record, "wrote"))}
                    </ul>
                  )}
                  {quiet.length > 0 && (
                    <ul className={cn("m-0 list-none p-0", visible && "border-t border-hair-2")}>
                      <Behind records={quiet} forceOpen={forceOpen(quiet)}>
                        {quiet.map((record) => row(record, "quiet"))}
                      </Behind>
                    </ul>
                  )}
                </div>
              </li>
            );
          })}
          {children}
        </ol>
      )}
    </KeepsPlace>
  );
}

function Behind({
  records,
  forceOpen,
  children,
}: {
  records: readonly TrailRecord[];
  forceOpen: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const shown = open || forceOpen;
  const described = useId();
  return (
    <>
      <BehindLine
        records={records}
        shown={shown}
        controls={described}
        onToggle={() => setOpen(!shown)}
      />
      {shown && (
        <li id={described} className="border-t border-hair-2 bg-paper/35">
          <ul className={CARD_ROWS}>{children}</ul>
        </li>
      )}
    </>
  );
}

export function TrailEmpty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <li
      data-empty=""
      className="flex flex-col items-center gap-3 rounded-sheet bg-paper-2 px-6 py-12 text-center shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <b className="text-body font-normal text-ink-2">{title}</b>
      {children}
    </li>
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
    <FoldRow
      words={
        state === "reading"
          ? "Reading further back."
          : state === "failed"
            ? "Atlas couldn't read further back; try again"
            : "Show earlier"
      }
      mark="down"
      indent={false}
      disabled={state === "reading" || offline}
      onOpen={onShow}
    />
  );
}
