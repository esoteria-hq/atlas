// What the area page draws round its board: `Under way` and the area's day before it, its routines
// and its apps after, each a stretch of the lane. A part with nothing is not drawn. `Under way` is
// a thin plum bar per chat, never a light.
import type { ReactNode } from "react";
import type { Connector } from "../../../api/connectors";
import type { CalendarMeeting } from "../../../api/meetings";
import { usePeople } from "../../../api/people";
import type { Routine } from "../../../api/routines";
import { useRepZone } from "../../../api/settings";
import { Icon } from "../../../components/icon";
import { WalkGroup } from "../../../components/walk";
import type { Light } from "../../../lib/lights";
import { clockIn } from "../../../lib/time";
import { lower } from "../../../lib/words";
import { useNavigator } from "../../../store/nav";
import { meetingName, startOf, useMe } from "../../calendar";
import { cardStatus } from "../../connectors";
import { HomeRow, HomeRows } from "../../home";
import { howOften, nextWhen } from "../../routines";
import { AppChip } from "./AppChip";
import type { AreaChat, RunProgress } from "./board-data";
import { ALL_IN, BRIEF_READY, ROUTINE, SHELF } from "./board-words";
import { briefOf, guestWords, JoinKey, joinsNow } from "./meetings";
import { RunningBar, runningTitle } from "./RunningBar";
import { AllKey, Panel } from "./Shelf";

export function UnderWay({
  running,
  progress,
}: {
  running: readonly AreaChat[];
  /** How far each chat has got, when its task says. */
  progress?: ReadonlyMap<string, RunProgress> | undefined;
}) {
  const navigator = useNavigator();
  if (running.length === 0) return null;
  return (
    <div data-shelf="underWay" className="contents">
      <WalkGroup name={SHELF.underWay}>
        <ul className="work-wide -m-3 box-content flex list-none flex-col gap-2 overflow-y-auto p-3">
          {running.map((one) => (
            <li key={one.id} data-walk-item="" data-walk-name={runningTitle(one)}>
              <RunningBar
                title={runningTitle(one)}
                progress={progress?.get(one.id) ?? null}
                onOpen={() => navigator.go("session", { id: one.id })}
              />
            </li>
          ))}
        </ul>
      </WalkGroup>
    </div>
  );
}

/** Rows about one thing, on one sheet. */
function SideCard({
  id,
  label,
  light,
  all,
  children,
}: {
  id: keyof typeof ALL_IN;
  label: string;
  light: Light;
  /** To the page that lists them all. */
  all: () => void;
  children: ReactNode;
}) {
  return (
    <div data-shelf={id} className="contents">
      <WalkGroup name={label} keys={<AllKey label={ALL_IN[id]} run={all} />}>
        <Panel label={label} light={light} className="work-wide p-1.5">
          <HomeRows>{children}</HomeRows>
        </Panel>
      </WalkGroup>
    </div>
  );
}

/** Today's meetings (Operations' `Today`; on Sales, those with a prospect or client): in
 * time order, each its time, its name and who is on it; the brief opens once it is a document,
 * else the meeting. The next one carries the Calendar's `Join` while it is under way or within 15
 * minutes. */
export function TodaySide({
  meetings,
  now,
}: {
  meetings: readonly CalendarMeeting[];
  now: number;
}) {
  const navigator = useNavigator();
  const people = usePeople(meetings.flatMap((m) => m.attendees)).data?.people ?? [];
  const me = useMe();
  const zone = useRepZone();
  if (meetings.length === 0) return null;
  return (
    <SideCard id="today" label={SHELF.today} light="dawn" all={() => navigator.go("calendar")}>
      {meetings.map((meeting, i) => {
        // As the Calendar prints a time, with am or pm.
        const time = clockIn(startOf(meeting, zone), zone);
        const name = meetingName(meeting);
        const who = guestWords(meeting, people, me);
        const brief = briefOf(meeting);
        return (
          <HomeRow
            key={meeting.id}
            lead={
              <span
                data-meeting-time=""
                className="w-14 flex-none text-meta font-medium text-ink-2"
              >
                {time}
              </span>
            }
            title={name}
            line={who}
            end={brief ? <span className="text-ink">{BRIEF_READY}</span> : undefined}
            label={`${time}, ${name}`}
            description={[who, brief ? BRIEF_READY : null].filter(Boolean).join(", ")}
            onOpen={() =>
              brief
                ? navigator.go("documents", { id: brief })
                : navigator.go("meeting", { id: meeting.id })
            }
            {...(i === 0 && joinsNow(meeting, now)
              ? { after: <JoinKey meeting={meeting} now={now} />, afterRoom: "pr-[64px]" }
              : {})}
          />
        );
      })}
    </SideCard>
  );
}

/** Apps on the lane: a column of them, each its mark, its name and how it stands. */
export function AppsStop({
  id,
  label,
  count,
  children,
}: {
  id: string;
  label: string;
  count?: number | undefined;
  children: ReactNode;
}) {
  return (
    <div data-shelf={id} className="contents">
      <WalkGroup name={label} count={count}>
        <ul
          aria-label={label}
          data-walk-item=""
          data-unpiled=""
          data-walk-name={label}
          className="m-0 flex w-[236px] list-none flex-col gap-0.5 overflow-y-auto p-0"
        >
          {children}
        </ul>
      </WalkGroup>
    </div>
  );
}

/** The area's apps (Marketing's `Channels`, Finance's `Money apps`), the lane's end. Each opens
 * Connectors on that app. */
export function AppsSide({
  id,
  label,
  apps,
  offline,
}: {
  id: "channels" | "moneyApps";
  label: string;
  apps: readonly Connector[];
  offline: boolean;
}) {
  const navigator = useNavigator();
  if (apps.length === 0) return null;
  return (
    <AppsStop id={id} label={label} count={apps.length}>
      {apps.map((app) => {
        const connected = app.status === "on" || app.status === "need";
        return (
          <AppChip
            key={app.id}
            app={app}
            line={
              connected
                ? app.access?.read?.found || app.reads || null
                : app.copy?.why || app.what || null
            }
            state={connected ? cardStatus(app, { offline }).words : null}
            stopped={app.status === "need"}
            onOpen={() => navigator.go("connectors", { id: app.id })}
          />
        );
      })}
    </AppsStop>
  );
}

/** The routines added from this area: each its name, when it runs next and the cadence in
 * the Routines page's words, the next run first so the narrow column cuts the cadence instead;
 * each opens the Routines page on it, `All N` the page. */
export function RoutinesSide({ routines, now }: { routines: readonly Routine[]; now: number }) {
  const navigator = useNavigator();
  const zone = useRepZone();
  if (routines.length === 0) return null;
  return (
    <SideCard
      id="routines"
      label={SHELF.routines}
      light="dawn"
      all={() => navigator.go("routines")}
    >
      {routines.map((routine) => {
        const next = routine.next ? nextWhen(routine.next, new Date(now), zone) : "";
        const line = next
          ? `${ROUTINE.next(next)} · ${lower(howOften(routine))}`
          : howOften(routine);
        return (
          <HomeRow
            key={routine.id}
            lead={<Icon name="repeat" className="text-ink-2" />}
            title={routine.name}
            line={line}
            label={routine.name}
            onOpen={() => navigator.go("routines", { id: routine.id })}
          />
        );
      })}
    </SideCard>
  );
}
