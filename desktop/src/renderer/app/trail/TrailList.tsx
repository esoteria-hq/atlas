// The Trail's list, as a statement: each day's rows flat on the page, in three weights.
import { type ReactNode, useId, useRef, useState } from "react";
import { useRepZone } from "../../api/settings";
import type { TrailRecord } from "../../api/trail";
import { isLong, KeepsPlace } from "../../components/long-list";
import { earlierStop, type EarlierStop, useEarlierFocus } from "../../components/use-earlier-focus";
import { useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { useMinute } from "../../lib/use-now";
import {
  behindKey,
  BehindLine,
  DayHead,
  daysOf,
  FLAT_ROWS,
  Row,
  type Weight,
  WroteHead,
} from "./trail-rows";
import { TrailLong } from "./TrailLong";
import { FoldRow } from "../home";
import { focusFree } from "../shell/keep-place";

export { rowId } from "./trail-rows";

interface Paging {
  next: string | null;
  last: string | null;
  view: string;
  edit: number;
  showingQuery: boolean;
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
    edit: number;
    flat: boolean;
    known: ReadonlySet<string>;
  } | null>(null);
  const read = request?.view === paging.view ? request : null;
  const available = paging.next !== null;
  const arrived = read?.cursor === paging.last ? read : null;
  const known =
    arrived && paging.showingQuery && arrived.edit === paging.edit ? arrived.known : null;
  const keepPager = !!(arrived?.flat && paging.showingQuery && !known && long && available);
  if (request && (!read || (arrived && !known && !keepPager))) setRequest(null);
  const [flatFocus, setFlatFocus] = useState<EarlierStop | { kind: "pager" } | null>(null);
  const keepStop =
    known &&
    flatFocus &&
    flatFocus.kind !== "pager" &&
    (flatFocus.kind === "row"
      ? known.has(flatFocus.key)
      : days.some((day) => day.quiet.length > 0 && behindKey(day) === flatFocus.key))
      ? flatFocus
      : null;
  const done = () => setRequest(null);
  const earlier = useEarlierFocus({
    list,
    find: findRef,
    arrival: known ? { kind: "handoff", known } : keepPager ? { kind: "pager" } : null,
    keepStop,
    long,
    available,
    done,
    focusFree: (held) => focusFree(list.current?.closest("main") ?? null, { held }),
  });
  const trackFlatFocus = (node: EventTarget | null) => {
    setFlatFocus(earlier.isPager(node) ? { kind: "pager" } : earlierStop(node));
  };
  const attachFlat = (element: HTMLElement | null) => {
    const release = attach(element);
    if (!element) return;
    earlier.attachFlat(element);
    return () => {
      earlier.retireFlat(element);
      release?.();
    };
  };
  const showEarlier = () => {
    if (paging.next === null || read || offline || paging.state === "reading") return;
    earlier.reset();
    trackFlatFocus(document.activeElement);
    const requested = {
      cursor: paging.next,
      view: paging.view,
      edit: paging.edit,
      flat: !long,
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
          keepStop={keepStop}
          keepPager={keepPager && flatFocus?.kind === "pager" && !offline}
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
            if (read) trackFlatFocus(event.target);
          }}
          onBlur={(event) => {
            const to = event.relatedTarget;
            if (read && !(to instanceof Node && event.currentTarget.contains(to)))
              setFlatFocus(null);
          }}
          className="m-0 flex min-w-0 list-none flex-col gap-8 p-0"
        >
          {days.map((group) => {
            const { day, acted, wrote, quiet } = group;
            const focusKey = behindKey(group);
            return (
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
                    <Behind
                      focusKey={focusKey}
                      records={quiet}
                      forceOpen={forceOpen(quiet)}
                      onExpanded={(shown) => {
                        if (!read) return;
                        const focused = earlierStop(document.activeElement);
                        if (focused?.kind === "fold" && focused.key === focusKey)
                          setFlatFocus({ ...focused, shown });
                      }}
                    >
                      {quiet.map((record) => row(record, "quiet"))}
                    </Behind>
                  </ul>
                )}
              </li>
            );
          })}
          {end}
        </ol>
      )}
    </KeepsPlace>
  );
}

function Behind({
  focusKey,
  records,
  forceOpen,
  onExpanded,
  children,
}: {
  focusKey: string;
  records: readonly TrailRecord[];
  forceOpen: boolean;
  onExpanded: (shown: boolean) => void;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const shown = open || forceOpen;
  const described = useId();
  return (
    <>
      <BehindLine
        focusKey={focusKey}
        records={records}
        shown={shown}
        controls={described}
        onToggle={() => {
          setOpen(!shown);
          onExpanded(!shown || forceOpen);
        }}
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
