// What the area page draws beside its board (the Work redesign): `Under way` over the board, and in
// the right column the area's day or its apps, then its routines, each a card of Home's rows. A
// part with nothing is not drawn. `Under way` is a thin plum bar per chat, never a light.
import type { ReactNode } from "react";
import type { Connector } from "../../../api/connectors";
import type { Meeting } from "../../../api/meetings";
import { usePeople } from "../../../api/people";
import { type Routine, useRoutinesZone } from "../../../api/routines";
import { Icon } from "../../../components/icon";
import { SectionLabel } from "../../../components/page";
import { clockOf } from "../../../lib/time";
import { lower } from "../../../lib/words";
import { useNavigator } from "../../../store/nav";
import { meetingName, startOf, useMe } from "../../calendar";
import { statusOf } from "../../connectors";
import { HomeRow, HomeRows, HomeSection } from "../../home";
import { howOften, nextWhen } from "../../routines";
import { CONNECT } from "../work-words";
import { AppMark } from "./AppMark";
import type { AreaChat, RunProgress } from "./board-data";
import { allOf, BRIEF_READY, ROUTINE, SHELF } from "./board-words";
import { briefOf, guestWords, JoinKey, joinsNow } from "./meetings";
import { RunningBar, runningTitle } from "./RunningBar";

/** A card of the right column. */
export const SIDE_CARD = "rounded-sheet bg-paper-2 px-3 pt-3.5 pb-2 shadow-(--shadow-card)";

export function UnderWay({
  running,
  progress,
}: {
  running: readonly AreaChat[];
  /** How far each chat has got, when its task says (A-R34). */
  progress?: ReadonlyMap<string, RunProgress> | undefined;
}) {
  const navigator = useNavigator();
  if (running.length === 0) return null;
  return (
    <section data-shelf="underWay" aria-label={SHELF.underWay} className="flex flex-col gap-3">
      <SectionLabel>{SHELF.underWay}</SectionLabel>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {running.map((one) => (
          <li key={one.id}>
            <RunningBar
              title={runningTitle(one)}
              progress={progress?.get(one.id) ?? null}
              onOpen={() => navigator.go("session", { id: one.id })}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

function SideCard({
  id,
  label,
  count,
  all,
  children,
}: {
  id: string;
  label: string;
  count?: number;
  /** `All N`, to the page that lists them all. */
  all?: () => void;
  children: ReactNode;
}) {
  return (
    <div data-shelf={id} className={SIDE_CARD}>
      <HomeSection
        label={label}
        {...(count !== undefined ? { count } : {})}
        {...(all && count !== undefined ? { more: { label: allOf(count), go: all } } : {})}
      >
        <HomeRows>{children}</HomeRows>
      </HomeSection>
    </div>
  );
}

/** Today's meetings (Operations' `Today`; on Sales, those with a prospect or client, A-R25): in
 * time order, each its time, its name and who is on it; the brief opens once it is a document,
 * else the meeting. The next one carries the Calendar's `Join` while it is under way or within 15
 * minutes (A-R57). `All N` goes to the Calendar. */
export function TodaySide({ meetings, now }: { meetings: readonly Meeting[]; now: number }) {
  const navigator = useNavigator();
  const people = usePeople(meetings.flatMap((m) => m.attendees)).data?.people ?? [];
  const me = useMe();
  if (meetings.length === 0) return null;
  return (
    <SideCard
      id="today"
      label={SHELF.today}
      count={meetings.length}
      all={() => navigator.go("calendar")}
    >
      {meetings.map((meeting, i) => {
        // As the Calendar prints a time, with am or pm (E-5).
        const time = clockOf(startOf(meeting));
        const name = meetingName(meeting);
        const who = guestWords(meeting, people, me);
        const brief = briefOf(meeting);
        return (
          <HomeRow
            key={meeting.id}
            lead={
              <span
                data-meeting-time=""
                className="w-14 flex-none text-meta font-medium text-ink-2 tabular-nums"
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

/** The area's apps (Marketing's `Channels`, Finance's `Money apps`): each its own mark, its name,
 * what Atlas found or reads there, and its state in the Connectors page's words, the pause mark
 * when it needs the user. One not connected says why to connect it, else what it is for, and
 * `Connect`. Each opens Connectors on that app. */
export function AppsSide({
  id,
  label,
  apps,
  offline,
  now,
}: {
  id: "channels" | "moneyApps";
  label: string;
  apps: readonly Connector[];
  offline: boolean;
  now: number;
}) {
  const navigator = useNavigator();
  if (apps.length === 0) return null;
  return (
    <SideCard id={id} label={label} count={apps.length}>
      {apps.map((app) => {
        const connected = app.status === "on" || app.status === "need";
        const stopped = app.status === "need";
        const line = connected ? app.found || app.reads || null : app.why || app.what || null;
        const state = connected ? statusOf(app, offline, new Date(now)) : CONNECT;
        return (
          <HomeRow
            key={app.id}
            lead={
              <span
                data-app-row={app.id}
                className="flex flex-none [&>span]:size-8 [&>span]:rounded-lg"
              >
                <AppMark c={app} />
              </span>
            }
            title={app.name}
            line={line}
            end={
              <span className="inline-flex items-center gap-1.5">
                {stopped && <Icon name="pause" size="xs" className="size-2.5 text-ink" />}
                <span className={stopped || !connected ? "font-medium text-ink" : undefined}>
                  {state}
                </span>
              </span>
            }
            label={app.name}
            description={[line, state].filter(Boolean).join(", ")}
            onOpen={() => navigator.go("connectors", { id: app.id })}
          />
        );
      })}
    </SideCard>
  );
}

/** The routines added from this area (A-R29): each its name, when it runs next and the cadence in
 * the Routines page's words, the next run first so the narrow column cuts the cadence instead;
 * each opens the Routines page on it, `All N` the page. */
export function RoutinesSide({ routines, now }: { routines: readonly Routine[]; now: number }) {
  const navigator = useNavigator();
  const zone = useRoutinesZone();
  if (routines.length === 0) return null;
  return (
    <SideCard
      id="routines"
      label={SHELF.routines}
      count={routines.length}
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
            icon="repeat"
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
