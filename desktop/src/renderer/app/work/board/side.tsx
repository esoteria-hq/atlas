// What the area page draws beside its board (the Work redesign): `Under way` over the board, and in
// the right column the area's day or its apps, then its routines, each a card of Home's rows. A
// part with nothing is not drawn. `Under way` is a thin plum bar per chat, never a light.
import type { ReactNode } from "react";
import type { Connector } from "../../../api/connectors";
import type { CalendarMeeting } from "../../../api/meetings";
import { usePeople } from "../../../api/people";
import type { Routine } from "../../../api/routines";
import { useRepZone } from "../../../api/settings";
import { Icon } from "../../../components/icon";
import { SectionLabel } from "../../../components/page";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { clockOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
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
  /** How far each chat has got, when its task says. */
  progress?: ReadonlyMap<string, RunProgress> | undefined;
}) {
  const navigator = useNavigator();
  if (running.length === 0) return null;
  return (
    <section data-shelf="underWay" aria-label={SHELF.underWay} className="flex flex-col gap-3">
      <SectionLabel>{SHELF.underWay}</SectionLabel>
      <ul className="m-0 grid list-none grid-cols-1 gap-2.5 p-0 min-[640px]:grid-cols-2 min-[1040px]:grid-cols-4">
        {running.map((one) => (
          <li key={one.id} className="min-w-0">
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

/** Today's meetings (Operations' `Today`; on Sales, those with a prospect or client): in
 * time order, each its time, its name and who is on it; the brief opens once it is a document,
 * else the meeting. The next one carries the Calendar's `Join` while it is under way or within 15
 * minutes. `All N` goes to the Calendar. */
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
  if (meetings.length === 0) return null;
  return (
    <SideCard
      id="today"
      label={SHELF.today}
      count={meetings.length}
      all={() => navigator.go("calendar")}
    >
      {meetings.map((meeting, i) => {
        // As the Calendar prints a time, with am or pm.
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

/** The area's apps (Marketing's `Channels`, Finance's `Money apps`): rendered as a uniform
 * 3-column horizontal strip of quiet chalk cards below Start something. Each opens Connectors on
 * that app. */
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
  const headingId = `shelf-${id}`;
  return (
    <section aria-labelledby={headingId} data-shelf={id} className="flex flex-col gap-3">
      <SectionLabel id={headingId} as="h2" count={apps.length}>
        {label}
      </SectionLabel>
      <ul className="m-0 grid list-none grid-cols-1 gap-2.5 p-0 min-[640px]:grid-cols-2 min-[960px]:grid-cols-3">
        {apps.map((app) => {
          const connected = app.status === "on" || app.status === "need";
          const stopped = app.status === "need";
          const line = connected
            ? app.access?.read?.found || app.reads || null
            : app.copy?.why || app.what || null;
          const state = connected ? statusOf(app, offline, new Date(now)) : CONNECT;
          return (
            <li key={app.id} className="min-w-0">
              <button
                type="button"
                data-raw="tile"
                {...ROVING_ROW}
                data-tile-cell=""
                aria-label={app.name}
                aria-description={[line, state].filter(Boolean).join(", ")}
                onClick={() => navigator.go("connectors", { id: app.id })}
                className={cn(
                  "flex h-full min-h-13 w-full items-center gap-3 rounded-[10px] bg-paper px-3.5 py-3 text-left shadow-(--shadow-line) outline-offset-2",
                  "transition-[background-color,box-shadow] duration-(--dur-tap) ease-(--ease-paper) hover:bg-paper-2 hover:shadow-(--shadow-edge) motion-reduce:transition-none",
                )}
              >
                <span
                  data-app-row={app.id}
                  className="flex flex-none [&>span]:size-[34px] [&>span]:rounded-[10px]"
                >
                  <AppMark c={app} />
                </span>
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-meta font-medium text-ink">{app.name}</span>
                  {line && <span className="line-clamp-2 text-faint text-ink-3">{line}</span>}
                </span>
                <span
                  className={cn(
                    "inline-flex flex-none items-center gap-1.5 text-faint",
                    !connected
                      ? "h-7 rounded-full bg-paper-2 px-3 font-medium text-ink shadow-(--shadow-edge)"
                      : stopped
                        ? "font-medium text-ink"
                        : "text-ink-3",
                  )}
                >
                  {stopped && <Icon name="pause" size="xs" className="size-2.5 text-ink" />}
                  <span>{state}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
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
