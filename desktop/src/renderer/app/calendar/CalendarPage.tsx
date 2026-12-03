// The connected calendar month, chosen day, invitation creation and meeting links.
import "./calendar.css";
import { useFromRest } from "../../components/use-roving-list";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import type { RefObject } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { FindTime } from "./FindTime";
import { NewMeetingForm } from "./NewMeetingForm";
import { type Meeting, type MeetingsRead, useMeetings } from "../../api/meetings";
import { type Person, usePeople } from "../../api/people";
import { Icon } from "../../components/icon";
import { Page, type Stat } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { LineAsk } from "../page-ask/LineAsk";
import { calendarAsk } from "../page-ask/page-asks";
import { useScreenMeta } from "../shell/screen-meta";
import { calendarLine } from "./calendar-line";
import {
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
import { DayRail } from "./DayRail";
import type { DocKey } from "./meeting-docs";
import { MonthGrid } from "./MonthGrid";
import { useCalendarView } from "./use-calendar-view";
import { useJoin } from "./use-join";
import { nextFrame } from "../../lib/timers";
import { RecordingKeys } from "../meeting";
import { withContent } from "../../components/content-words";

/** How often the page reads the clock again: "in 20 min" moves on. */
const CLOCK_MS = 30_000;

/** The month on screen and this month, read; the Rolodex's people; today's next call; the chosen
 * day and its open meeting. */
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
  const [dayFrom, dayTo] = dayWindow(new Date(y, mo, d));
  const detail = useMeetings(dayFrom, dayTo, !!month.data?.incomplete);
  const dayList = month.data?.incomplete ? (detail.data?.meetings ?? []) : onDay(list, y, mo, d);
  // One read of the people the month names, its organizers and a day read past it among them, so
  // a day picked and a meeting opened name their guests at once (a read of their own drew a
  // letter of each address first, then their initials).
  const people =
    usePeople(namedIn([...list, ...(month.data?.incomplete ? dayList : [])])).data?.people ?? [];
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

/** A meeting's page, opened on the document pressed. */
function useOpenMeeting() {
  const navigator = useNavigator();
  return (m: Meeting, doc?: DocKey) =>
    navigator.go("meeting", { id: m.id, ...(doc ? { tab: doc } : {}) });
}

export function CalendarPage() {
  const [creating, setCreating] = useState(false);
  // The key that opens a new meeting: closing Find a time or the form puts focus back on it
  // (Rule C.5).
  const createKey = useRef<HTMLButtonElement | null>(null);
  const navigator = useNavigator();
  const now = useNow(CLOCK_MS);
  const today = new Date(now);
  const view = useCalendarView(today);
  const { y, mo } = view;
  const data = useCalendarData(view, today, now);
  // Coming back to Calendar on a meeting (Escape up a meeting's crumb, which names it) that is not
  // on the chosen day: its day is chosen, with it open, so the meeting left is on screen and the
  // keyboard finds it again (Rule C.6, D-b5).
  const named = view.open && view.open !== "none" ? view.open : null;
  const away =
    named && !data.dayList.some((m) => m.id === named)
      ? data.list.find((m) => m.id === named)
      : undefined;
  const awayDay = away ? new Date(startOf(away)).getDate() : null;
  const pickAway = useEffectEvent((day: number, id: string) => view.pick(day, id));
  // Once per meeting named off its day.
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
  // No calendar connected and nothing recorded (REDESIGN-R5 06): one raised line and one key over
  // the dimmed month, no Atlas line, no day column, no New meeting.
  const noCalendar = month.data?.calendar === "off" && month.data.meetings.length === 0;
  // R54: ArrowDown from rest lands on today's cell (the month's arrows take over from there), or
  // on Connect when Atlas has no calendar to show.
  useFromRest(() =>
    document.querySelector<HTMLElement>(
      noCalendar ? ".cal-grid [data-main-key]" : ".cal-grid .day.today .day-key",
    ),
  );
  useScreenMeta({ crumbs: [["Calendar"]], title: `${monthName(y, mo)} ${y}` });

  return (
    <Page
      title={
        <>
          <span className="sr-only">Calendar,</span> {monthName(y, mo)} {y}
        </>
      }
      stats={
        // R53: with no calendar Atlas cannot see the day, so it cannot count it.
        thisMonth.data && !noCalendar
          ? thisMonth.data.transcriptOnly || line.ask
            ? // R125: the line already says the brief is ready, so the stat does not say it again.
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
        noCalendar ? undefined : (
          <LineAsk
            // R133: the meetings' names and times in the line are content, the rest Atlas's own.
            text={withContent(line.text, [...data.list, ...current].map(meetingName))}
            acts={line.acts}
            spec={{
              ...calendarAsk({
                month: `${monthName(y, mo)} ${y}`,
                today: todays.map((m) => `${timeOf(m)} ${meetingName(m)}`),
                next: nextUp ? meetingName(nextUp) : null,
                connected: thisMonth.data?.calendar === "connected",
              }),
              // R125: a line naming the next meeting, its brief ready, asks what follows from it.
              ...(line.ask && { example: line.ask }),
              // A line that says Atlas can't reach the calendar offers no example (N1).
              ...((month.isError || thisMonth.isError) && { example: undefined }),
            }}
          />
        )
      }
    >
      <CalendarSettings
        read={month.data}
        day={new Date(y, mo, d)}
        now={now}
        people={people}
        creating={creating}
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
  const { month, list, next, d, dayList, open, detail, people } = data;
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
  /** No calendar: New meeting is not drawn (a key that can't work is noise). */
  noCalendar: boolean;
  atToday: boolean;
  createKey: RefObject<HTMLButtonElement | null>;
  onCreate: () => void;
}) {
  const sources = useSources();
  return (
    <div className="flex items-center gap-2">
      {sources.createMeeting && <RecordingKeys meetingId={null} />}
      {/* R97: the same ghost text key as Record a meeting; at rest the page has no black key. */}
      {sources.createMeeting && !noCalendar && (
        <Button ref={createKey} size="sm" variant="ghost" disabled={!connected} onClick={onCreate}>
          New meeting
        </Button>
      )}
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
  createKey,
  onClose,
}: {
  read: MeetingsRead | null | undefined;
  day: Date;
  now: number;
  people: readonly Person[];
  creating: boolean;
  createKey: RefObject<HTMLButtonElement | null>;
  onClose: () => void;
}) {
  const sources = useSources();
  const [byHand, setByHand] = useState(false);
  const queries = useQueryClient();
  // Find a time and the form are open things on the page, so one Escape closes the top one
  // wherever focus is (Rule B, `OpenLayer`); closing leaves focus on the key that opened it
  // (Rule C.5).
  const close = () => {
    setByHand(false);
    onClose();
    createKey.current?.focus();
  };
  return (
    <>
      {read?.calendar_problem && <p role="status">{read.calendar_problem}</p>}
      {read?.accounts && read.accounts.length > 1 && (
        <label className="mb-3 flex items-center gap-2">
          Calendar account
          <select
            value={read.connection_id ?? ""}
            onChange={(event) => {
              void sources.selectCalendar?.(event.target.value).then(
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
          </select>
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
          onByHand={() => setByHand(true)}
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

/** On one column, the day picked scrolls into view and focus goes with it. */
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

/** Today's calls, and the briefs ready for calls still ahead: only those above zero (R97: a zero
 * is not a stat). All zero, no line. */
export const stats = (today: number, briefs: number): Stat[] =>
  (
    [
      ["cal", today, "today"],
      ["doc", briefs, briefs === 1 ? "brief ready" : "briefs ready"],
    ] as Stat[]
  ).filter(([, value]) => typeof value === "number" && value > 0);

/** Earlier month, back to today (quiet while today is chosen), later month. */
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
      {/* A word, not a symbol (no diamond); quiet while today is already chosen. */}
      {/* R65: a ghost text key, no ringed pill. */}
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

/** A month changed in place is said; the month the page opened on is not. */
function useMonthSaid(y: number, mo: number): string {
  const [first] = useState(`${y}-${mo}`);
  return first === `${y}-${mo}` ? "" : `${monthName(y, mo)} ${y}.`;
}
