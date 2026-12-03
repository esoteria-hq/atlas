// A start's true subject (FIX-SPEC-VISUAL V-R5, V-R8; RULINGS-AREAS S-36): what a start is about in
// this user's own work today, drawn before its kind's drawing. From this table only, never derived
// any other way, and only from real reads: with no such person or meeting there is no subject and
// the tile falls to the next rule down (the drawing alone).
// - `Who to answer first`, `What still needs your answer`: up to three Rolodex people who wait on
//   the user (`waiting_on_user`), as faces, two at most (see `MOST_SUBJECT_FACES`).
// - `A plan for a call`: the next meeting today with someone from outside the user's team, as its
//   time.
// A tile with a subject names it on its line in words (ESO-168, `subjectLines`).
import type { RolodexPageEntry } from "../../../contract/generated";
import type { Meeting } from "../../api/meetings";
import { clockOf } from "../../lib/time";
import { meetingName, startOf } from "../calendar";
import { firstNameOf, nameOf } from "../rolodex";
import { meetingsToday } from "./board/MeetingTile";
import { forMeeting, waitOnYou } from "./work-words";

/** The most faces a subject shows: two whole 24 px faces, side by side (W-2), beside the 22 px
 * glyph; the table's three would overlap or cut it. */
export const MOST_SUBJECT_FACES = 2;

export type Subject =
  { kind: "faces"; names: readonly string[] } | { kind: "time"; time: string; title: string };

/** The table: which starters have a subject, and of what kind. */
export const SUBJECT_OF: Readonly<Record<string, Subject["kind"]>> = {
  "sales-inbox": "faces",
  "email-management": "faces",
  "pre-call-plan": "time",
};

export interface SubjectReads {
  pages: readonly Pick<RolodexPageEntry, "kind" | "name" | "waiting_on_user" | "updated">[];
  /** The day's meetings; null with the calendar off. */
  meetings: readonly Meeting[] | null;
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
      (m) => !m.internal && m.attendees.length > 0 && startOf(m) >= reads.now,
    );
    return next ? { kind, time: clockOf(startOf(next)), title: meetingName(next) } : null;
  }
  return null;
}

/** The lines that name `subject` on its tile, longest first: its people by their whole names, as
 * the Rolodex spells them, then by their first when no two share one; its meeting by its name. */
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
