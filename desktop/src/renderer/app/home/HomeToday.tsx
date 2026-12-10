// Home's Today: the user's meetings still to come today, a line each, opening the meeting.
import { type CalendarMeeting, useMeetings } from "../../api/meetings";
import { useRepZone } from "../../api/settings";
import { clockIn, dayStartIn } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { HomeRow, HomeRows, HomeSection, HomeMore } from "./home-parts";

export interface Today {
  left: CalendarMeeting[];
  next: { title: string; time: string } | null;
}

export function useToday(): Today {
  const zone = useRepZone();
  const now = useNow(60_000);
  const from = dayStartIn(now, zone);
  const read = useMeetings(from, dayStartIn(from + 36 * 3_600_000, zone));
  const left = (read.data?.meetings ?? [])
    .filter((m) => !m.allDay && new Date(m.end).getTime() > now)
    .sort((a, b) => a.start.localeCompare(b.start));
  const first = left[0];
  return {
    left,
    next: first ? { title: first.title, time: clockIn(new Date(first.start), zone) } : null,
  };
}

export function HomeToday({ today }: { today: Today }) {
  const navigator = useNavigator();
  const zone = useRepZone();
  if (today.left.length === 0) return null;
  return (
    <HomeSection
      label="Meetings"
      count={today.left.length}
      more={{ label: "Calendar", go: () => navigator.go("calendar") }}
    >
      <HomeRows>
        {today.left.slice(0, TODAY_ROWS).map((m) => {
          const time = clockIn(new Date(m.start), zone);
          const brief =
            m.brief.state === "ready" ? "Brief ready" : m.brief.skip ? "Nothing to prep" : null;
          return (
            <HomeRow
              key={m.id}
              lead={
                <span className="w-[72px] flex-none text-row leading-[1.55] font-medium whitespace-nowrap text-ink tabular-nums">
                  {time}
                </span>
              }
              title={m.title || m.attendees.join(", ")}
              line={m.attendees.slice(0, 3).join(", ") || undefined}
              end={brief ? <span className="text-meta text-ink-3">{brief}</span> : undefined}
              label={`${time} ${m.title}`}
              onOpen={() => navigator.go("meeting", { id: m.id })}
            />
          );
        })}
        {today.left.length > TODAY_ROWS && (
          <HomeMore
            words={`${today.left.length - TODAY_ROWS} more today`}
            onOpen={() => navigator.go("calendar")}
          />
        )}
      </HomeRows>
    </HomeSection>
  );
}

const TODAY_ROWS = 4;
