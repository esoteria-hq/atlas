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
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { AtlasLine, Page, type Stat } from "../../components/page";
import { Button } from "../../components/ui/button";
import { Segmented } from "../../components/ui/segmented";
import { Select } from "../../components/ui/select";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { PageAsk } from "../page-ask/PageAsk";
import { calendarAsk } from "../page-ask/page-asks";
import { useScreenMeta } from "../shell/screen-meta";
import { calendarLine, laterThan } from "./calendar-line";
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
import { DayView } from "./DayView";
import { dayOf, dayStart, type Zone } from "../../lib/day-clock";
import { wouldCover } from "./day-lane";
import type { Span } from "./day-ribbon";
import { namesOf } from "./MeetingLeaf";
import { useMe } from "./MeetingGuests";
import { guestsOf, whoOf } from "./meeting-people";
import { mondayOf, WeekGrid } from "./WeekGrid";
import type { DocKey } from "./meeting-docs";
import { useCalendarView } from "./use-calendar-view";
import { useJoin } from "./use-join";
import { RecordingKeys } from "../meeting";
import { withContent } from "../../components/content-words";

const CLOCK_MS = 30_000;
/** In a month's last days, Coming up reads the next month too. */
const DAYS_LOOKING_ON = 10;
const DAYS_LOOKING_BACK = 2;

function useCalendarData(
  view: ReturnType<typeof useCalendarView>,
  today: Date,
  now: number,
  zone: Zone,
) {
  const { y, mo } = view;
  const [monthFrom, monthTo] = monthWindow(y, mo, zone);
  const month = useMeetings(monthFrom, monthTo);
  const [thisMonthFrom, thisMonthTo] = monthWindow(today.getFullYear(), today.getMonth(), zone);
  const thisMonth = useMeetings(thisMonthFrom, thisMonthTo);
  const list = month.data?.meetings ?? [];
  const current = thisMonth.data?.meetings ?? [];
  const isThisMonth = y === today.getFullYear() && mo === today.getMonth();
  const next = nextToday(current, now, zone);
  const firstBusy = list.length
    ? dayOf(Math.min(...list.map((m) => startOf(m, zone))), zone).getDate()
    : 1;
  const d = view.d ?? (isThisMonth ? today.getDate() : firstBusy);
  // What comes next runs past the month's end, so its last days aren't followed by nothing.
  const [nextFrom, nextTo] = monthWindow(y, mo + 1, zone);
  const monthEnds = new Date(y, mo + 1, 0).getDate() - d < DAYS_LOOKING_ON;
  const after = useMeetings(nextFrom, nextTo, monthEnds);
  const later = monthEnds
    ? [
        ...list,
        ...(after.data?.meetings ?? []).filter((m) => !list.some((other) => other.id === m.id)),
      ]
    : list;
  // The lane runs a day past the month either way: walking back off its start needs that day.
  const [beforeFrom, beforeTo] = monthWindow(y, mo - 1, zone);
  const before = useMeetings(beforeFrom, beforeTo, d <= DAYS_LOOKING_BACK);
  const earlier = d <= DAYS_LOOKING_BACK ? (before.data?.meetings ?? []) : [];
  const [dayFrom, dayTo] = dayWindow(new Date(y, mo, d), zone);
  const detail = useMeetings(dayFrom, dayTo, !!month.data?.incomplete);
  const dayList = month.data?.incomplete
    ? (detail.data?.meetings ?? [])
    : onDay(list, y, mo, d, zone);
  const around = [...earlier, ...later, ...(month.data?.incomplete ? dayList : [])].filter(
    (m, i, all) => all.findIndex((other) => other.id === m.id) === i,
  );
  const people = usePeople(namedIn(around)).data?.people ?? [];
  const named = around.find((m) => m.id === view.open);
  // A day's next meeting stands open on arrival, unless that would hide another; once today's
  // are over, the last of them, whose write-up comes next.
  const first =
    dayList.find((m) => m.id === next?.id) ??
    dayList.find((m) => !isOver(m, now, zone)) ??
    (isThisMonth && d === today.getDate() ? dayList.at(-1) : dayList[0]) ??
    null;
  const open =
    view.open === "none"
      ? null
      : (named ?? (view.walked || (first && wouldCover(first, dayList)) ? null : first));
  return {
    month,
    thisMonth,
    list,
    later,
    around,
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
  const [making, setMaking] = useState<Span | null>(null);
  const make = (slot: Span) => {
    setMaking(slot);
    setByHand(true);
    setCreating(true);
  };
  const createKey = useRef<HTMLButtonElement | null>(null);
  const navigator = useNavigator();
  const now = useNow(CLOCK_MS);
  const zone = useRepZone();
  const today = dayOf(now, zone);
  const view = useCalendarView(today);
  const { y, mo } = view;
  const data = useCalendarData(view, today, now, zone);
  const away = view.asked ? data.list.find((m) => m.id === view.asked) : undefined;
  const awayDay = away ? dayOf(startOf(away, zone), zone).getDate() : null;
  const pickAway = useEffectEvent((day: number, id: string) => view.pick(day, id));
  const asked = view.asked;
  useEffect(() => {
    if (asked && awayDay !== null) pickAway(awayDay, asked);
  }, [asked, awayDay]);
  const { month, thisMonth, current, isThisMonth, next, d, people } = data;
  const openMeeting = useOpenMeeting();
  const joining = useJoin(now);
  const joined = joining.inCall;
  const todays = onDay(
    current,
    today.getFullYear(),
    today.getMonth(),
    today.getDate(),
    zone,
  ).filter((m) => !isAllDay(m));
  const briefs = current.filter((m) => !isOver(m, now, zone) && m.brief.state === "ready").length;
  const nextUp = current.find((m) => !isAllDay(m) && startOf(m, zone) > now);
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
    zone,
  });
  const said = useMonthSaid(y, mo);
  // None connected, or an Atlas that reads none yet: either way the one thing to do is connect one.
  const noCalendar =
    month.isSuccess &&
    (!month.data || (month.data.calendar === "off" && month.data.meetings.length === 0));
  useFromRest(() =>
    document.querySelector<HTMLElement>(
      noCalendar ? ".no-calendar-says [data-main-key]" : ".day-strip .day-key.today",
    ),
  );
  useScreenMeta({ crumbs: [["Calendar"]], title: `${monthName(y, mo)} ${y}` });

  const failed = month.isError || (isThisMonth && thisMonth.isError);
  const showTopLine = !noCalendar && failed;
  // Another month, or one still being read, says so under the title, where nothing moves for it.
  const saysMonth = !noCalendar && !showTopLine && (!isThisMonth || thisMonth.isPending);
  const names = [...data.list, ...current].map(meetingName);
  const { example: baseExample, ...restAsk } = calendarAsk({
    month: `${monthName(y, mo)} ${y}`,
    today: todays.map((m) => `${timeOf(m, zone)} ${meetingName(m)}`),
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
          <MonthSteps onShift={view.shift} />
        </>
      }
      measure="walk"
      className="calendar-page"
      about={
        <>
          {saysMonth && <span>{withContent(line.text, names)}</span>}
          <AccountChoice read={month.data} />
        </>
      }
      stats={
        thisMonth.data && !noCalendar && isThisMonth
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
          <AtlasLine text={withContent(line.text, names)} acts={line.acts} />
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
        making={making}
        onByHand={setByHand}
        createKey={createKey}
        onClose={() => {
          setCreating(false);
          setMaking(null);
        }}
      />
      <p className="sr-only" role="status" aria-live="polite">
        {said}
      </p>
      <CalendarDays
        data={data}
        view={view}
        now={now}
        zone={zone}
        making={making}
        onMake={make}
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
  zone,
  making,
  onMake,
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
  zone: Zone;
  making: Span | null;
  onMake: (slot: Span) => void;
  joining: ReturnType<typeof useJoin>;
  openMeeting: ReturnType<typeof useOpenMeeting>;
}) {
  const { month, later, current, around, next, d, dayList, open, detail, people } = data;
  const { y, mo } = view;
  const { inCall: joined, join } = joining;
  const canMake = !!useMeetingsApi().createMeeting && month.data?.calendar === "connected";
  const week = useWeek(new Date(y, mo, d), view.span === "week", later, zone);
  if (view.span === "week" && month.isSuccess && !noCalendar)
    return (
      <WeekGrid
        day={new Date(y, mo, d)}
        now={now}
        zone={zone}
        meetings={week.meetings}
        facesOf={week.facesOf}
        making={making}
        onMake={canMake ? onMake : undefined}
        onDayPick={(day) => {
          view.moveTo(day);
          view.show("day");
        }}
        onOpen={(m) => openMeeting(m)}
      />
    );
  const partial = !!month.data?.incomplete;
  const reading = month.isPending || (partial && detail.isPending);
  const failed = month.isError || (partial && detail.isError);
  return (
    <DayView
      view={view}
      d={d}
      meetings={
        partial
          ? [...around.filter((m) => !dayList.some((o) => o.id === m.id)), ...dayList]
          : around
      }
      later={later}
      people={people}
      now={now}
      zone={zone}
      state={failed ? "failed" : reading ? "reading" : "ready"}
      connected={month.data?.calendar === "connected"}
      open={open}
      next={next}
      soon={
        new Set([...current, ...later].filter((m) => startOf(m, zone) > now).map((m) => m.id)).size
      }
      upNext={laterThan([...current, ...later], now, zone)}
      joined={joined}
      making={making}
      moves={{
        toggle: (m) => view.set({ open: m.id === open?.id ? "none" : m.id }),
        join,
        open: openMeeting,
      }}
      onMake={canMake ? onMake : undefined}
      over={
        noCalendar ? (
          <div className="no-calendar-says">
            <div className="raise flex items-center gap-4 px-4 py-3">
              <span className="text-body text-ink">
                Connect a calendar and Atlas sees your day.
              </span>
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
        ) : undefined
      }
    />
  );
}

/** The week a day is in: the month's meetings at once, its own read where it runs into another. */
function useWeek(day: Date, shown: boolean, known: readonly CalendarMeeting[], zone: Zone) {
  const monday = mondayOf(day);
  const next = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 7);
  const read = useMeetings(dayStart(monday, zone), dayStart(next, zone), shown);
  const meetings = read.data?.meetings ?? known;
  const people = usePeople(shown ? namedIn(meetings) : []).data?.people ?? [];
  const me = useMe();
  return {
    meetings,
    facesOf: (m: CalendarMeeting) => namesOf(guestsOf(whoOf(m.attendees, people, me))),
  };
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
  return (
    <div className="calendar-keys flex flex-wrap items-center justify-end gap-2 max-[760px]:justify-start">
      {meetingsApi.createMeeting && <RecordingKeys meetingId={null} />}
      {meetingsApi.createMeeting && !noCalendar && (
        <Button ref={createKey} size="sm" variant="quiet" disabled={!connected} onClick={onCreate}>
          <Icon name="plus" size="xs" />
          <span className="max-[1240px]:sr-only">New meeting</span>
        </Button>
      )}
      {!noCalendar && (
        <Segmented
          label="Show"
          size="sm"
          value={view.span}
          options={[
            { value: "day", label: "Day" },
            { value: "week", label: "Week" },
          ]}
          onChange={view.show}
        />
      )}
      <DayKeys
        by={view.span}
        atToday={atToday}
        onShift={(by) =>
          view.moveTo(
            new Date(view.y, view.mo, (view.d ?? 1) + (view.span === "week" ? 7 * by : by)),
          )
        }
        onToday={view.toToday}
      />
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
  making,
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
  making: Span | null;
  onByHand: (byHand: boolean) => void;
  createKey: RefObject<HTMLButtonElement | null>;
  onClose: () => void;
}) {
  const zone = useRepZone();
  const close = () => {
    onByHand(false);
    onClose();
    createKey.current?.focus();
  };
  return (
    <>
      {read?.calendar_problem && <p role="status">{read.calendar_problem}</p>}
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
          day={making ? dayOf(making.start, zone) : day}
          at={making}
          account={read?.accounts?.find((a) => a.id === read?.connection_id)}
          onClose={close}
        />
      )}
    </>
  );
}

/** Which connected calendar the page reads, where there are several. */
function AccountChoice({ read }: { read: MeetingsRead | null | undefined }) {
  const meetingsApi = useMeetingsApi();
  const queries = useQueryClient();
  if (!read?.accounts || read.accounts.length < 2) return null;
  return (
    <Select
      look="bare"
      className="calendar-account"
      aria-label="Calendar account"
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
  );
}

export const stats = (today: number, briefs: number): Stat[] =>
  (
    [
      ["cal", today, "today"],
      ["doc", briefs, briefs === 1 ? "brief ready" : "briefs ready"],
    ] as Stat[]
  ).filter(([, value]) => typeof value === "number" && value > 0);

/** From month to month, beside the month's own name. */
function MonthSteps({ onShift }: { onShift: (by: number) => void }) {
  return (
    <span className="month-steps">
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label="Earlier month"
        title="Earlier month"
        onClick={() => onShift(-1)}
      >
        <Icon name="left" size="s" />
      </Button>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label="Later month"
        title="Later month"
        onClick={() => onShift(1)}
      >
        <Icon name="right" size="s" />
      </Button>
    </span>
  );
}

function DayKeys({
  by,
  atToday,
  onShift,
  onToday,
}: {
  by: "day" | "week";
  atToday: boolean;
  onShift: (by: number) => void;
  onToday: () => void;
}) {
  // Whole words, so the app map's own check finds them here.
  const [earlier, later] =
    by === "week" ? ["Earlier week", "Later week"] : ["The day before", "The day after"];
  return (
    <div data-ui-anchor="months" className="flex items-center gap-1">
      <Button
        variant="quiet"
        size="icon-sm"
        aria-label={earlier}
        title={earlier}
        onClick={() => onShift(-1)}
      >
        <Icon name="left" size="s" />
      </Button>
      <Button
        variant="quiet"
        size="sm"
        aria-label="Back to today"
        aria-pressed={atToday}
        onClick={onToday}
      >
        <span className={atToday ? "text-ink-3" : undefined}>Today</span>
      </Button>
      <Button
        variant="quiet"
        size="icon-sm"
        aria-label={later}
        title={later}
        onClick={() => onShift(1)}
      >
        <Icon name="right" size="s" />
      </Button>
    </div>
  );
}

function useMonthSaid(y: number, mo: number): string {
  const [first] = useState(`${y}-${mo}`);
  return first === `${y}-${mo}` ? "" : `${monthName(y, mo)} ${y}.`;
}
