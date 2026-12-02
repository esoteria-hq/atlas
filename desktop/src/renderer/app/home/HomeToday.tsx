// Home's "Today": the rep's meetings still to come today, a line each (time, title, who, what it
// is worth with its book's dot, whether the brief is ready), opening the meeting. None left: the
// section isn't drawn.
import { type Meeting, useMeetings } from "../../api/meetings";
import { clockOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { HomeRow, HomeRows, HomeSection, HomeMore } from "./home-parts";

export interface Today {
  left: Meeting[];
  next: { title: string; time: string } | null;
}

export function useToday(): Today {
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  const from = start.getTime();
  const read = useMeetings(from, from + 864e5);
  const now = useNow(60_000);
  const left = (read.data?.meetings ?? [])
    .filter((m) => !m.allDay && new Date(m.end).getTime() > now)
    .sort((a, b) => a.start.localeCompare(b.start));
  const first = left[0];
  return {
    left,
    next: first ? { title: first.title, time: clockOf(new Date(first.start)) } : null,
  };
}

export function HomeToday({ today }: { today: Today }) {
  const navigator = useNavigator();
  if (today.left.length === 0) return null;
  return (
    <HomeSection label="Today" more={{ label: "Calendar", go: () => navigator.go("calendar") }}>
      <HomeRows>
        {/* The next few calls; a heavy day says how many more rather than pushing the rest of
            Home screens down. */}
        {today.left.slice(0, TODAY_ROWS).map((m) => {
          const time = clockOf(new Date(m.start));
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
              line={[m.attendees.slice(0, 3).join(", "), brief].filter(Boolean).join(" · ")}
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

/** Calls Home lists before "N more today". */
const TODAY_ROWS = 4;
