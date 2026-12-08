// The Trail's list, as a statement: each day's rows flat on the page, in three weights.
import { type ReactNode, useId, useRef, useState } from "react";
import { useRepZone } from "../../api/settings";
import type { TrailRecord } from "../../api/trail";
import { isLong, KeepsPlace } from "../../components/long-list";
import { activityKey, useEarlierFocus } from "../../components/use-earlier-focus";
import { useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { useMinute } from "../../lib/use-now";
import { BehindLine, DayHead, daysOf, FLAT_ROWS, Row, type Weight, WroteHead } from "./trail-rows";
import { TrailLong } from "./TrailLong";
import { FoldRow } from "../home";
import { focusFree } from "../shell/keep-place";

export { rowId } from "./trail-rows";

interface Paging {
  next: string | null;
  last: string | null;
  view: string;
  state: "idle" | "reading" | "failed";
  load: (cursor: string) => Promise<boolean>;
}

export function TrailList({
  records,
  offline,
  openRun,
  narrow,
  finding,
  isOpen,
  canOpen,
  onOpen,
  onCloseRun,
  inView = null,
  findRef,
  paging,
  children,
}: {
  records: readonly TrailRecord[];
  offline: boolean;
  openRun: string | null;
  narrow: boolean;
  finding: boolean;
  isOpen: (record: TrailRecord) => boolean;
  canOpen: (record: TrailRecord) => boolean;
  onOpen: (record: TrailRecord) => void;
  onCloseRun: () => void;
  inView?: string | null;
  findRef: React.RefObject<HTMLInputElement | null>;
  paging: Paging;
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
      canOpen={canOpen(record)}
      onOpen={() => onOpen(record)}
      onCloseRun={onCloseRun}
    />
  );
  const rows = (list: readonly TrailRecord[], weight: Weight) =>
    list.map((record) => row(record, weight));
  const { ref: rowsRef, onKeyDown, onFocus } = useRovingList<HTMLElement>({ fromRest: true });
  const list = useRef<HTMLElement>(null);
  const attach = (element: HTMLElement | null) => {
    list.current = element;
    return rowsRef(element);
  };
  const long = isLong(records.length);
  const days = daysOf(records, now, useRepZone());
  const forceOpen = (quiet: readonly TrailRecord[]) =>
    finding || quiet.some((r) => isOpen(r) || r.id === openRun);
  const [request, setRequest] = useState<{
    cursor: string;
    view: string;
    known: ReadonlySet<string>;
  } | null>(null);
  const read = request?.view === paging.view ? request : null;
  if (request && !read) setRequest(null);
  const known = read && read.cursor === paging.last ? read.known : null;
  const available = paging.next !== null;
  const [flatFocus, setFlatFocus] = useState<string | null>(null);
  const keepRow = known && flatFocus && known.has(flatFocus) ? flatFocus : null;
  const done = () => setRequest(null);
  const earlier = useEarlierFocus({
    list,
    find: findRef,
    known,
    long,
    available,
    done,
    focusFree: (held) => focusFree(list.current?.closest("main") ?? null, { held }),
  });
  const attachFlat = (element: HTMLElement | null) => {
    const release = attach(element);
    if (!element) return;
    return () => {
      earlier.retireFlat(element);
      release?.();
    };
  };
  const showEarlier = () => {
    if (paging.next === null || read || offline || paging.state === "reading") return;
    earlier.reset();
    setFlatFocus(activityKey(document.activeElement));
    const requested = {
      cursor: paging.next,
      view: paging.view,
      known: new Set(records.map((record) => record.id)),
    };
    setRequest(requested);
    void paging.load(requested.cursor).then((loaded) => {
      if (!loaded) setRequest((current) => (current === requested ? null : current));
    });
  };
  const end = (
    <>
      {children}
      {available && (
        <ShowEarlier
          state={paging.state}
          offline={offline}
          onShow={showEarlier}
          buttonRef={earlier.attachButton}
        />
      )}
    </>
  );
  return (
    <KeepsPlace long={long}>
      {long ? (
        <TrailLong
          days={days}
          row={row}
          forceOpen={forceOpen}
          inView={inView}
          list={{ ref: attach, onKeyDown, onFocus }}
          keepRow={keepRow}
          earlier={
            known && {
              known,
              available,
              openable: (record) => record.inboxRun !== undefined || canOpen(record),
            }
          }
        >
          {children || available ? end : null}
        </TrailLong>
      ) : (
        <ol
          ref={attachFlat}
          onKeyDown={onKeyDown}
          onFocus={(event) => {
            onFocus(event);
            if (read) setFlatFocus(activityKey(event.target));
          }}
          onBlur={(event) => {
            const to = event.relatedTarget;
            if (read && to instanceof Node && !event.currentTarget.contains(to)) setFlatFocus(null);
          }}
          className="m-0 flex min-w-0 list-none flex-col gap-8 p-0"
        >
          {days.map(({ day, acted, wrote, quiet }) => (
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
          {end}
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
        <li id={described}>
          <ul className={cn(FLAT_ROWS, "pb-1.5 pl-6")}>{children}</ul>
        </li>
      )}
    </>
  );
}

export function TrailEmpty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <li data-empty="" className="mt-[18vh] flex flex-col items-center gap-3 text-center">
      <b className="text-body font-normal text-ink-2">{title}</b>
      {children}
    </li>
  );
}

export function ShowEarlier({
  state,
  offline,
  onShow,
  buttonRef,
}: {
  state: "idle" | "reading" | "failed";
  offline: boolean;
  onShow: () => void;
  buttonRef?: React.Ref<HTMLButtonElement>;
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
      disabled={offline}
      manualFocus={{ ref: buttonRef, busy: state === "reading" }}
      onOpen={onShow}
    />
  );
}
