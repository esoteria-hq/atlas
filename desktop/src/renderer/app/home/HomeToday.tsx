// Home's Today: the user's next meetings today, a leaf each, opening the meeting.
import { useDocuments } from "../../api/documents";
import { type CalendarMeeting, useMeetings } from "../../api/meetings";
import { useRepZone } from "../../api/settings";
import { Button } from "../../components/ui/button";
import { clockIn, dayStartIn } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { HomeRow, HomeRows, HomeSection, HomeMore } from "./home-parts";
import { useOpenDoc } from "./use-open-doc";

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

const TODAY_LEAVES = 2;

/** The meetings Home gives a leaf: the next two. */
export const meetingLeaves = (today: Today): CalendarMeeting[] => today.left.slice(0, TODAY_LEAVES);

/** How soon it is, while that says more than its time: "in 25 min", "now". */
function soon(start: number, now: number): string | null {
  const minutes = Math.round((start - now) / 60_000);
  if (minutes <= 0) return "now";
  return minutes < 60 ? `in ${minutes} min` : null;
}

export function HomeToday({ today }: { today: Today }) {
  const navigator = useNavigator();
  const zone = useRepZone();
  const now = useNow(60_000);
  const documents = useDocuments().data?.documents ?? [];
  const openDoc = useOpenDoc();
  if (today.left.length === 0) return null;
  return (
    <HomeSection label="Meetings" count={today.left.length}>
      <HomeRows>
        {meetingLeaves(today).map((m) => {
          const start = new Date(m.start).getTime();
          const time = clockIn(start, zone);
          const brief =
            m.brief.state === "ready" ? "Brief ready" : m.brief.skip ? "Nothing to prep" : null;
          const doc = documents.find((one) => one.kind === "pre" && one.meeting?.id === m.id);
          const who = m.attendees.slice(0, 3).join(", ");
          return (
            <HomeRow
              key={m.id}
              icon="cal"
              title={m.title || who}
              fact={doc?.line || who || undefined}
              when={
                <>
                  <b className="font-medium text-ink">{time}</b>
                  {soon(start, now) && ` · ${soon(start, now)}`}
                </>
              }
              end={
                m.brief.state === "ready" ? (
                  <span className="home-leaf-brief">Brief</span>
                ) : undefined
              }
              {...(doc && {
                hoverActions: (
                  <Button size="sm" variant="quiet" onClick={() => openDoc(doc)}>
                    Read the brief
                  </Button>
                ),
              })}
              time={{
                at: start,
                ends: new Date(m.end).getTime(),
                title: m.title || "A meeting",
              }}
              label={`${time} ${m.title}`}
              description={[who, brief].filter(Boolean).join(", ")}
              listKey={`meeting:${m.id}`}
              onOpen={() => navigator.go("meeting", { id: m.id })}
            />
          );
        })}
        {today.left.length > TODAY_LEAVES && (
          <HomeMore
            words={`${today.left.length - TODAY_LEAVES} more today`}
            onOpen={() => navigator.go("calendar")}
          />
        )}
      </HomeRows>
    </HomeSection>
  );
}
