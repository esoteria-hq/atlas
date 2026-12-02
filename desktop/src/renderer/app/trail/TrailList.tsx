// The Trail's list, as a statement (Akash, round 6: "show this information to the user in a better
// manner"): each day is its rows flat on the page (REDESIGN-R5 P2), in three weights. First what Atlas
// did in the rep's name or that carries a door: a full row saying what, on whose say-so, and, in the
// right-hand column like a bank statement, what it put in play and when. Then what it wrote for the
// rep, a line each. Last its housekeeping (reads, holds on the rep's own calendar, things learned),
// folded into one "Behind the scenes" line that sums them in words with counts (`behindSaid`), open
// while finding or when a row there was asked for. A record
// being written leads and says "now". A row the user hasn't seen is told by its weight (R47); nothing
// is raised at rest. A row opens where it leads, or an inbox read's result in place; one with nowhere to go yet is disabled.
// More than `LONG_LIST` records draw only what is in view (TrailLong.tsx), in the same look.
import { type ReactNode, useId, useState } from "react";
import type { TrailRecord } from "../../api/trail";
import { isLong, KeepsPlace } from "../../components/long-list";
import { useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { BehindLine, DayHead, daysOf, FLAT_ROWS, Row, type Weight, WroteHead } from "./trail-rows";
import { TrailLong } from "./TrailLong";
import { FoldRow } from "../home";

export { rowId } from "./trail-rows";

export function TrailList({
  records,
  now,
  offline,
  openRun,
  narrow,
  finding,
  isOpen,
  canOpen,
  onOpen,
  onCloseRun,
  inView = null,
  children,
}: {
  records: readonly TrailRecord[];
  now: Date;
  offline: boolean;
  /** The inbox read whose result is open in its row. */
  openRun: string | null;
  /** A file is open beside the list: each record keeps to one line, without its column. */
  narrow: boolean;
  /** Find has words in it: every day's housekeeping shows, so a match is never folded away. */
  finding: boolean;
  /** The record open beside the list, or asked for from elsewhere (the What Atlas did pane, a
   * Result on Home). */
  isOpen: (record: TrailRecord) => boolean;
  canOpen: (record: TrailRecord) => boolean;
  onOpen: (record: TrailRecord) => void;
  onCloseRun: () => void;
  /** A record asked for from elsewhere, which a long list scrolls to and draws. */
  inView?: string | null;
  /** What the list ends with: an empty state, or Show earlier. */
  children?: ReactNode;
}) {
  const row = (record: TrailRecord, weight: Weight) => (
    <Row
      key={record.id}
      record={record}
      weight={weight}
      offline={offline}
      runOpen={record.id === openRun}
      selected={isOpen(record)}
      narrow={narrow}
      canOpen={canOpen(record)}
      onOpen={() => onOpen(record)}
      onCloseRun={onCloseRun}
    />
  );
  const rows = (list: readonly TrailRecord[], weight: Weight) =>
    list.map((record) => row(record, weight));
  const { ref: rowsRef, onKeyDown, onFocus } = useRovingList<HTMLElement>({ fromRest: true });
  // Housekeeping shows while finding, or when a row in it is open or asked for.
  const forceOpen = (quiet: readonly TrailRecord[]) =>
    finding || quiet.some((r) => isOpen(r) || r.id === openRun);
  const long = isLong(records.length);
  return (
    <KeepsPlace long={long}>
      {long ? (
        <div ref={rowsRef} onKeyDown={onKeyDown} onFocus={onFocus} className="min-w-0">
          <TrailLong days={daysOf(records, now)} row={row} forceOpen={forceOpen} inView={inView}>
            {children}
          </TrailLong>
        </div>
      ) : (
        <ol
          ref={rowsRef}
          onKeyDown={onKeyDown}
          onFocus={onFocus}
          className="m-0 flex min-w-0 list-none flex-col gap-8 p-0"
        >
          {daysOf(records, now).map(({ day, acted, wrote, quiet }) => (
            // R67: Written for you and Behind the scenes are sections for spacing: 32 px above
            // each, 12 px from a label to its first row.
            <li key={day} className="flex flex-col gap-3">
              <DayHead day={day} />
              {acted.length > 0 && <ul className={FLAT_ROWS}>{rows(acted, "acted")}</ul>}
              {wrote.length > 0 && (
                <section className={cn("flex flex-col gap-3", acted.length > 0 && "mt-5")}>
                  <WroteHead />
                  <ul className={FLAT_ROWS}>{rows(wrote, "wrote")}</ul>
                </section>
              )}
              {quiet.length > 0 && (
                <ul
                  className={cn(
                    "m-0 list-none p-0",
                    (acted.length > 0 || wrote.length > 0) && "mt-5",
                  )}
                >
                  <Behind records={quiet} forceOpen={forceOpen(quiet)}>
                    {quiet.map((record) => row(record, "quiet"))}
                  </Behind>
                </ul>
              )}
            </li>
          ))}
          {children}
        </ol>
      )}
    </KeepsPlace>
  );
}

/** A day's housekeeping, folded to one line that sums what it holds in words with counts. */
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
        <li id={described}>
          <ul className={cn(FLAT_ROWS, "pb-1.5 pl-6")}>{children}</ul>
        </li>
      )}
    </>
  );
}

/** The list's own last row: why it is empty, and the way back to everything. */
export function TrailEmpty({ title, children }: { title: string; children?: ReactNode }) {
  // R29's empty look: one line, one key at most, in the first screen's upper third.
  return (
    <li data-empty="" className="mt-[18vh] flex flex-col items-center gap-3 text-center">
      <b className="text-body font-normal text-ink-2">{title}</b>
      {children}
    </li>
  );
}

/** Show earlier, while there is more to read. */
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
    // R99: a fold row, 44 px, that reads more in place.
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
