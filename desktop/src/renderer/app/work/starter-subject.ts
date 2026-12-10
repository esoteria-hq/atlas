// A start's true subject: what a start is about in the user's own work today, from this table only.
import type { RolodexPageEntry } from "../../../contract/generated";
import type { CalendarMeeting } from "../../api/meetings";
import { clockOf } from "../../lib/time";
import { meetingName, startOf } from "../calendar";
import { firstNameOf, nameOf } from "../rolodex";
import { meetingsToday } from "./board/meetings";
import { forMeeting, waitOnYou } from "./work-words";

export const MOST_SUBJECT_FACES = 2;

export type Subject =
  { kind: "faces"; names: readonly string[] } | { kind: "time"; time: string; title: string };

export const SUBJECT_OF: Readonly<Record<string, Subject["kind"]>> = {
  "sales-inbox": "faces",
  "email-management": "faces",
  "pre-call-plan": "time",
};

export interface SubjectReads {
  pages: readonly Pick<RolodexPageEntry, "kind" | "name" | "waiting_on_user" | "updated">[];
  /** The day's meetings; null with the calendar off. */
  meetings: readonly CalendarMeeting[] | null;
  now: number;
}

/** `starterId`'s subject today, or null when it has none in the table or none is true now. */
export function subjectOf(starterId: string, reads: SubjectReads): Subject | null {
  const kind = SUBJECT_OF[starterId];
  if (kind === "faces") {
    const names = reads.pages
      .filter((page) => page.kind === "person" && page.waiting_on_user)
      .sort((a, b) => b.updated.localeCompare(a.updated))
      .slice(0, MOST_SUBJECT_FACES)
      .map((page) => page.name);
    return names.length ? { kind, names } : null;
  }
  if (kind === "time") {
    if (!reads.meetings) return null;
    const next = meetingsToday(reads.meetings, reads.now).find(
      (m) => !m.flags?.internal && m.attendees.length > 0 && startOf(m) >= reads.now,
    );
    return next ? { kind, time: clockOf(startOf(next)), title: meetingName(next) } : null;
  }
  return null;
}

/** Lines naming `subject` on its tile, longest first: whole names, then first names when unique. */
export function subjectLines(subject: Subject): string[] {
  if (subject.kind === "time") return [forMeeting(subject.title)];
  const whole = subject.names.map((name) =>
    name.includes("@") ? name : nameOf({ name, email: name }),
  );
  const firsts = subject.names.map(firstNameOf);
  const lines = [waitOnYou(whole)];
  if (new Set(firsts).size === firsts.length) lines.push(waitOnYou(firsts));
  return [...new Set(lines)];
}
