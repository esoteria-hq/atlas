// Sample meetings for development (see sample.ts), around the sample documents and people: today's
// pipeline review and the Globex renewal call (its brief written), yesterday's Acme check-in
// (written up), a kickoff and an offsite ahead, and an earlier call no one recorded. Dated from
// the moment they're read.
import type { Meeting, MeetingsRead } from "./meetings";
import { on } from "./sample-dates";

const dayOf = (days: number) => on(days, 12).slice(0, 10);
const ME = "Dana Whitfield";

const MEETINGS: () => Meeting[] = () => [
  {
    id: "m-pipeline",
    title: "Pipeline review",
    start: on(0, 10),
    end: on(0, 10, 30),
    attendees: ["Sam Okafor", ME],
    internal: true,
    brief: { state: "absent" },
  },
  {
    id: "m-globex",
    title: "Globex renewal call",
    start: on(0, 14, 30),
    end: on(0, 15),
    attendees: ["Marcus Lee", ME],
    joinUrl: "https://meet.google.com/abc-defg-hij",
    brief: { state: "ready", documentId: "pre-globex" },
  },
  {
    id: "m-acme",
    title: "Acme check-in",
    start: on(-1, 15),
    end: on(-1, 15, 45),
    attendees: ["Priya Shah", ME],
    brief: { state: "ready", documentId: "pre-acme" },
    writeUp: { state: "ready", documentId: "post-acme" },
    transcript: { state: "ready" },
  },
  {
    id: "m-northwind",
    title: "Northwind: pricing",
    start: on(-6, 11),
    end: on(-6, 11, 30),
    attendees: ["Tom Berg", ME],
    brief: { state: "absent" },
  },
  {
    id: "m-contoso",
    title: "Contoso: pilot kickoff",
    start: on(3, 11),
    end: on(3, 12),
    attendees: ["Elena Novak", ME],
    joinUrl: "https://zoom.us/j/123456789",
    brief: { state: "absent" },
  },
  {
    id: "m-offsite",
    title: "Sales offsite",
    start: on(5, 0),
    end: on(7, 0),
    allDay: { from: dayOf(5), to: dayOf(7) },
    attendees: [],
    internal: true,
    brief: { state: "absent" },
  },
];

export async function sampleMeetings(from: number, to: number): Promise<MeetingsRead> {
  const meetings = MEETINGS().filter((m) => Date.parse(m.end) > from && Date.parse(m.start) < to);
  return { meetings, calendar: "connected" };
}
