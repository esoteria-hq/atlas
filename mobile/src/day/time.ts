import type {
  BusySpan,
  CalendarFreeBusyResult,
  Meeting,
} from "../../../desktop/src/contract/generated";

const two = (n: number) => String(n).padStart(2, "0");
export const dayKey = (d: Date) =>
  `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
export const timeKey = (d: Date) =>
  `${two(d.getHours())}:${two(d.getMinutes())}`;
export const shift = (d: Date, count: number) =>
  new Date(d.getFullYear(), d.getMonth(), d.getDate() + count);
export const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
export const monthLabel = (d: Date, width: number) =>
  d.toLocaleDateString(undefined, {
    month: width < 370 ? "short" : "long",
    year: "numeric",
  });
export const dateLabel = (d: Date) =>
  d.toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
export const windowFor = (d: Date, count: number) => ({
  start: shift(d, 0).toISOString(),
  end: shift(d, count).toISOString(),
});

export function wallTime(date: string, time: string) {
  const d = new Date(`${date}T${time}:00`);
  return dayKey(d) === date && timeKey(d) === time ? d : null;
}

export function onDay(
  event: Pick<Meeting, "start" | "end" | "all_day">,
  d: Date,
) {
  if (event.all_day)
    return (
      event.start.slice(0, 10) <= dayKey(d) &&
      event.end.slice(0, 10) > dayKey(d)
    );
  return (
    Date.parse(event.start) < shift(d, 1).getTime() &&
    Date.parse(event.end) > shift(d, 0).getTime()
  );
}

export function parseGuests(text: string) {
  return [
    ...new Set(
      text
        .toLowerCase()
        .split(/[,;\s]+/)
        .filter(Boolean),
    ),
  ];
}

export const addressValid = (s: string) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(s);
export const overlaps = (a: BusySpan, b: BusySpan) =>
  Date.parse(a.start) < Date.parse(b.end) &&
  Date.parse(a.end) > Date.parse(b.start);

export function available(
  day: Date,
  minutes: number,
  guests: string[],
  data: CalendarFreeBusyResult,
  now: number,
) {
  const unknown = guests.filter((g) => !data.guests[g]);
  const blocks: BusySpan[] = [];
  const busy = [
    ...(data.mine ?? []),
    ...guests.flatMap((g) => data.guests[g] ?? []),
  ];
  if (data.mine && !data.incomplete && minutes > 0) {
    const start = shift(day, 0);
    const end = shift(day, 0);
    start.setHours(9);
    end.setHours(18);
    for (
      let t = start.getTime();
      t + minutes * 60_000 <= end.getTime();
      t += 30 * 60_000
    ) {
      if (t < now + 15 * 60_000) continue;
      const slot = {
        start: new Date(t).toISOString(),
        end: new Date(t + minutes * 60_000).toISOString(),
      };
      if (!busy.some((span) => overlaps(slot, span))) blocks.push(slot);
    }
  }
  return { unknown, blocks, busy };
}

export const meetingName = (m: Meeting) =>
  m.title || m.attendees.join(", ") || "Untitled meeting";
export const meetingRoute = (m: Meeting) => ({
  pathname: "/meeting" as const,
  params: { id: m.id, start: m.start, connection: m.connection_id ?? "" },
});

export function invitation(
  draft: {
    title: string;
    guests: string[];
    agenda: string;
    location: string;
    conference: boolean;
    account: string;
    minutes: number;
  },
  slots: BusySpan[],
) {
  const title = draft.title.trim();
  const { guests } = draft;
  if (
    !title ||
    !draft.account ||
    !guests.every(addressValid) ||
    guests.length > 100 ||
    !slots.length ||
    slots.length > 3 ||
    new Set(slots.map((s) => s.start)).size !== slots.length
  )
    return null;
  if (slots.length === 1)
    return {
      kind: "invite" as const,
      params: {
        ...slots[0],
        title,
        attendees: guests,
        agenda: draft.agenda.trim(),
        location: draft.location.trim(),
        conference: draft.conference,
        connection_id: draft.account,
      },
    };
  if (!guests.length || guests.length > 10) return null;
  return {
    kind: "offer" as const,
    params: {
      title,
      guests,
      note: draft.agenda.trim(),
      duration_minutes: draft.minutes,
      connection_id: draft.account,
      blocks: [...slots].sort(
        (a, b) => Date.parse(a.start) - Date.parse(b.start),
      ),
    },
  };
}
