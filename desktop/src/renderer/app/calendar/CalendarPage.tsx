// The connected calendar month, chosen day, invitation creation and meeting links.
import "./calendar.css";
import { useFromRest } from "../../components/use-roving-list";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import type { RefObject } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useMeetingsApi } from "../../api/live-meetings";
import { toast } from "../../components/toast";
import { FindTime } from "./FindTime";
import { NewMeetingForm } from "./NewMeetingForm";
import { type CalendarMeeting, type MeetingsRead, useMeetings } from "../../api/meetings";
import { type Person, usePeople } from "../../api/people";
import { Icon } from "../../components/icon";
import { AtlasLine, Page, type Stat } from "../../components/page";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { PageAsk } from "../page-ask/PageAsk";
import { calendarAsk } from "../page-ask/page-asks";
import { useScreenMeta } from "../shell/screen-meta";
import { calendarLine } from "./calendar-line";
import {
  comingAfter,
  isAllDay,
  isOver,
  meetingName,
  monthName,
  monthWindow,
  dayWindow,
  namedIn,
  nextToday,
  onDay,
  startOf,
  timeOf,
} from "./calendar-words";
import { ComingUp, DayRail } from "./DayRail";
import type { DocKey } from "./meeting-docs";
import { MonthGrid } from "./MonthGrid";
import { useCalendarView } from "./use-calendar-view";
import { useJoin } from "./use-join";
import { nextFrame } from "../../lib/timers";
import { RecordingKeys } from "../meeting";
import { withContent } from "../../components/content-words";

const CLOCK_MS = 30_000;
/** In a month's last days, Coming up reads the next month too. */
const DAYS_LOOKING_ON = 10;

function useCalendarData(view: ReturnType<typeof useCalendarView>, today: Date, now: number) {
  const { y, mo } = view;
  const [monthFrom, monthTo] = monthWindow(y, mo);
  const month = useMeetings(monthFrom, monthTo);
  const [thisMonthFrom, thisMonthTo] = monthWindow(today.getFullYear(), today.getMonth());
  const thisMonth = useMeetings(thisMonthFrom, thisMonthTo);
  const list = month.data?.meetings ?? [];
  const current = thisMonth.data?.meetings ?? [];
  const isThisMonth = y === today.getFullYear() && mo === today.getMonth();
  const next = nextToday(current, now);
  const firstBusy = list.length ? new Date(Math.min(...list.map(startOf))).getDate() : 1;
  const d = view.d ?? (isThisMonth ? today.getDate() : firstBusy);
  // What comes next runs past the month's end, so its last days aren't followed by nothing.
  const [nextFrom, nextTo] = monthWindow(y, mo + 1);
  const monthEnds = new Date(y, mo + 1, 0).getDate() - d < DAYS_LOOKING_ON;
  const after = useMeetings(nextFrom, nextTo, monthEnds);
  const later = monthEnds
    ? [
        ...list,
        ...(after.data?.meetings ?? []).filter((m) => !list.some((other) => other.id === m.id)),
      ]
    : list;
  const [dayFrom, dayTo] = dayWindow(new Date(y, mo, d));
  const detail = useMeetings(dayFrom, dayTo, !!month.data?.incomplete);
  const dayList = month.data?.incomplete ? (detail.data?.meetings ?? []) : onDay(list, y, mo, d);
  const people =
    usePeople(namedIn([...later, ...(month.data?.incomplete ? dayList : [])])).data?.people ?? [];
  const open =
    view.open === "none"
      ? null
      : (dayList.find((m) => m.id === view.open) ??
        dayList.find((m) => m.id === next?.id) ??
        dayList.find((m) => !isOver(m, now)) ??
        dayList[0] ??
        null);
  return {
    month,
    thisMonth,
    list,
    later,
    current,
    isThisMonth,
    next,
    d,
    dayList,
    open,
    detail,
    people,
  };
}

function useOpenMeeting() {
  const navigator = useNavigator();
  return (m: CalendarMeeting, doc?: DocKey) =>
    navigator.go("meeting", { id: m.id, ...(doc ? { tab: doc } : {}) });
}

export function CalendarPage() {
  const [creating, setCreating] = useState(false);
  const [byHand, setByHand] = useState(false);
  const createKey = useRef<HTMLButtonElement | null>(null);
  const navigator = useNavigator();
  const now = useNow(CLOCK_MS);
  const today = new Date(now);
  const view = useCalendarView(today);
  const { y, mo } = view;
  const data = useCalendarData(view, today, now);
  const named = view.open && view.open !== "none" ? view.open : null;
  const away =
    named && !data.dayList.some((m) => m.id === named)
      ? data.list.find((m) => m.id === named)
      : undefined;
  const awayDay = away ? new Date(startOf(away)).getDate() : null;
  const pickAway = useEffectEvent((day: number, id: string) => view.pick(day, id));
  useEffect(() => {
    if (named && awayDay !== null) pickAway(awayDay, named);
  }, [named, awayDay]);
  const { month, thisMonth, current, isThisMonth, next, d, people } = data;
  const openMeeting = useOpenMeeting();
  const joining = useJoin(now);
  const joined = joining.inCall;
  const focus = useRailFocus(view.pick);
  const todays = onDay(current, today.getFullYear(), today.getMonth(), today.getDate()).filter(
    (m) => !isAllDay(m),
  );
  const briefs = current.filter((m) => !isOver(m, now) && m.brief.state === "ready").length;
  const nextUp = current.find((m) => !isAllDay(m) && startOf(m) > now);
  const line = calendarLine({
    y,
    mo,
    today,
    now,
    isThisMonth,
    month,
    thisMonth,
    next,
    joined,
    open: openMeeting,
    toToday: view.toToday,
    toConnectors: () => navigator.go("connectors"),
  });
  const said = useMonthSaid(y, mo);
  const noCalendar = month.data?.calendar === "off" && month.data.meetings.length === 0;
  useFromRest(() =>
    document.querySelector<HTMLElement>(
      noCalendar ? ".cal-grid [data-main-key]" : ".cal-grid .day.today .day-key",
    ),
  );
  useScreenMeta({ crumbs: [["Calendar"]], title: `${monthName(y, mo)} ${y}` });

  const showTopLine =
    !noCalendar &&
    (!isThisMonth ||
      thisMonth.isError ||
      month.isError ||
      thisMonth.isPending ||
      (!thisMonth.data && !month.data));
  const { example: baseExample, ...restAsk } = calendarAsk({
    month: `${monthName(y, mo)} ${y}`,
    today: todays.map((m) => `${timeOf(m)} ${meetingName(m)}`),
    next: nextUp ? meetingName(nextUp) : null,
    connected: thisMonth.data?.calendar === "connected",
  });
  const example = month.isError || thisMonth.isError ? undefined : line.ask || baseExample;
  const askSpec = { ...restAsk, ...(example !== undefined ? { example } : {}) };

  return (
    <Page
      title={
        <>
          <span className="sr-only">Calendar,</span> {monthName(y, mo)} {y}
        </>
      }
      docked={!noCalendar}
      stats={
        thisMonth.data && !noCalendar
          ? thisMonth.data.transcriptOnly || line.ask
            ? // The line already says the brief is ready, so the stat does not say it again.
              stats(todays.length, 0)
            : stats(todays.length, briefs)
          : []
      }
      right={
        <CalendarKeys
          view={view}
          connected={month.data?.calendar === "connected"}
          noCalendar={noCalendar}
          atToday={isThisMonth && d === today.getDate()}
          createKey={createKey}
          onCreate={() => setCreating(true)}
        />
      }
      line={
        showTopLine ? (
          <AtlasLine
            text={withContent(line.text, [...data.list, ...current].map(meetingName))}
            acts={line.acts}
          />
        ) : undefined
      }
    >
      <CalendarSettings
        read={month.data}
        day={new Date(y, mo, d)}
        now={now}
        people={people}
        creating={creating}
        byHand={byHand}
        onByHand={setByHand}
        createKey={createKey}
        onClose={() => setCreating(false)}
      />
      <p className="sr-only" role="status" aria-live="polite">
        {said}
      </p>
      <CalendarDays
        data={data}
        view={view}
        now={now}
        focus={focus}
        joining={joining}
        openMeeting={openMeeting}
        noCalendar={noCalendar}
        onConnect={() => navigator.go("connectors")}
      />
      {!noCalendar && <PageAsk spec={askSpec} chatFallback />}
    </Page>
  );
}

function CalendarDays({
  data,
  view,
  now,
  focus,
  joining,
  openMeeting,
  noCalendar,
  onConnect,
}: {
  noCalendar: boolean;
  onConnect: () => void;
  data: ReturnType<typeof useCalendarData>;
  view: ReturnType<typeof useCalendarView>;
  now: number;
  focus: ReturnType<typeof useRailFocus>;
  joining: ReturnType<typeof useJoin>;
  openMeeting: ReturnType<typeof useOpenMeeting>;
}) {
  const { month, list, later, next, d, dayList, open, detail, people } = data;
  const { y, mo } = view;
  const { rail, pick } = focus;
  const { inCall: joined, join } = joining;
  const grid = (
    <MonthGrid
      y={y}
      mo={mo}
      chosen={d}
      meetings={list}
      state={month.isPending ? "reading" : month.isError ? "failed" : "ready"}
      now={now}
      onPick={pick}
      onMove={view.moveTo}
    />
  );
  if (noCalendar)
    return (
      <div className="cal-grid relative grid-cols-1!">
        <div inert className="no-calendar opacity-40">
          {grid}
        </div>
        <div className="absolute inset-0 grid place-items-center">
          <div className="raise flex items-center gap-4 px-4 py-3">
            <span className="text-body text-ink">Connect a calendar and Atlas sees your day.</span>
            <Button
              size="sm"
              variant="primary"
              data-main-key=""
              data-page-act=""
              onClick={onConnect}
            >
              Connect
            </Button>
          </div>
        </div>
      </div>
    );
  return (
    <div className="cal-grid">
      <MonthGrid
        y={y}
        mo={mo}
        chosen={d}
        meetings={list}
        state={month.isPending ? "reading" : month.isError ? "failed" : "ready"}
        now={now}
        onPick={pick}
        onMove={view.moveTo}
      />
      <div className="day-column">
        <DayRail
          date={new Date(y, mo, d)}
          now={now}
          meetings={dayList}
          people={people}
          open={open}
          next={next}
          joined={joined}
          state={
            month.isPending || (month.data?.incomplete && detail.isPending)
              ? "reading"
              : month.isError || (month.data?.incomplete && detail.isError)
                ? "failed"
                : "ready"
          }
          connected={month.data?.calendar === "connected"}
          rail={rail}
          moves={{
            toggle: (m) => view.set({ d, open: m.id === open?.id ? "none" : m.id }),
            join,
            open: openMeeting,
          }}
        />
        <ComingUp
          meetings={comingAfter(later, new Date(y, mo, d), now)}
          now={now}
          people={people}
          onPick={(m) => {
            const on = new Date(startOf(m));
            if (on.getMonth() === mo) return pick(on.getDate(), m.id);
            view.set({ y: on.getFullYear(), mo: on.getMonth(), d: on.getDate(), open: m.id });
          }}
        />
      </div>
    </div>
  );
}

function CalendarKeys({
  view,
  connected,
  noCalendar,
  atToday,
  createKey,
  onCreate,
}: {
  view: ReturnType<typeof useCalendarView>;
  connected: boolean;
  noCalendar: boolean;
  atToday: boolean;
  createKey: RefObject<HTMLButtonElement | null>;
  onCreate: () => void;
}) {
  const meetingsApi = useMeetingsApi();
  const hasActions = Boolean(meetingsApi.createMeeting);
  return (
    <div className="flex flex-wrap items-center justify-end gap-2 max-[760px]:justify-start">
      {meetingsApi.createMeeting && <RecordingKeys meetingId={null} />}
      {meetingsApi.createMeeting && !noCalendar && (
        <Button ref={createKey} size="sm" variant="quiet" disabled={!connected} onClick={onCreate}>
          <Icon name="plus" size="xs" />
          New meeting
        </Button>
      )}
      {hasActions && <span aria-hidden="true" className="mx-1 h-4 w-px bg-hair-2" />}
      <MonthKeys atToday={atToday} onShift={view.shift} onToday={view.toToday} />
    </div>
  );
}
function CalendarSettings({
  read,
  day,
  now,
  people,
  creating,
  byHand,
  onByHand,
  createKey,
  onClose,
}: {
  read: MeetingsRead | null | undefined;
  day: Date;
  now: number;
  people: readonly Person[];
  creating: boolean;
  byHand: boolean;
  onByHand: (byHand: boolean) => void;
  createKey: RefObject<HTMLButtonElement | null>;
  onClose: () => void;
}) {
  const meetingsApi = useMeetingsApi();
  const queries = useQueryClient();
  const close = () => {
    onByHand(false);
    onClose();
    createKey.current?.focus();
  };
  return (
    <>
      {read?.calendar_problem && <p role="status">{read.calendar_problem}</p>}
      {read?.accounts && read.accounts.length > 1 && (
        <label className="flex flex-wrap items-center gap-2 text-meta text-ink-2">
          Calendar account
          <Select
            size="sm"
            value={read.connection_id ?? ""}
            onChange={(event) => {
              void meetingsApi.selectCalendar?.(event.target.value).then(
                () => queries.invalidateQueries({ queryKey: ["meetings"] }),
                () => toast("Atlas couldn't switch calendars. Try again."),
              );
            }}
          >
            {read.accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.address} ({a.provider === "google" ? "Google" : "Microsoft"})
              </option>
            ))}
          </Select>
        </label>
      )}
      {read?.incomplete && (
        <p role="status">
          The calendar returned only part of this month. Choose a day to read a smaller range.
        </p>
      )}
      {creating && !byHand && (
        <FindTime
          account={read?.accounts?.find((a) => a.id === read?.connection_id)}
          people={people}
          now={now}
          onClose={close}
          onByHand={() => onByHand(true)}
        />
      )}
      {creating && byHand && (
        <NewMeetingForm
          day={day}
          account={read?.accounts?.find((a) => a.id === read?.connection_id)}
          onClose={close}
        />
      )}
    </>
  );
}

function useRailFocus(choose: (day: number, open: string | null) => void) {
  const rail = useRef<HTMLElement>(null);
  const pick = (day: number, open: string | null = null) => {
    choose(day, open);
    if (!window.matchMedia?.("(max-width: 980px)").matches) return;
    nextFrame(() => {
      rail.current?.scrollIntoView({ block: "start" });
      rail.current?.focus({ preventScroll: true });
    });
  };
  return { rail, pick };
}

export const stats = (today: number, briefs: number): Stat[] =>
  (
    [
      ["cal", today, "today"],
      ["doc", briefs, briefs === 1 ? "brief ready" : "briefs ready"],
    ] as Stat[]
  ).filter(([, value]) => typeof value === "number" && value > 0);

function MonthKeys({
  atToday,
  onShift,
  onToday,
}: {
  atToday: boolean;
  onShift: (by: number) => void;
  onToday: () => void;
}) {
  return (
    <div data-ui-anchor="months" className="flex items-center gap-2">
      <Button
        variant="ghost"
        size="icon"
        aria-label="Earlier month"
        title="Earlier month"
        onClick={() => onShift(-1)}
      >
        <Icon name="left" size="s" />
      </Button>
      <Button
        variant="ghost"
        size="sm"
        aria-label="Back to today"
        aria-pressed={atToday}
        onClick={onToday}
      >
        <span className={atToday ? "text-ink-3" : undefined}>Today</span>
      </Button>
      <Button
        variant="ghost"
        size="icon"
        aria-label="Later month"
        title="Later month"
        onClick={() => onShift(1)}
      >
        <Icon name="right" size="s" />
      </Button>
    </div>
  );
}

function useMonthSaid(y: number, mo: number): string {
  const key = `${y}-${mo}`;
  const [first] = useState(key);
  const [moved, setMoved] = useState(false);
  if (!moved && key !== first) setMoved(true);
  return !moved && key === first ? "" : `${monthName(y, mo)} ${y}.`;
}
