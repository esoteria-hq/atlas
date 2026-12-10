// A Rolodex page's top notice and primary action: keep the top banner only for urgent notices.
import type { ReactNode } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import type { PersonReminder } from "../../api/person";
import type { RolodexPage } from "../../api/rolodex-pages";
import type { LineAct } from "../../components/page";
import { clockOf } from "../../lib/time";
import { lower } from "../../lib/words";
import type { SaidAs } from "../../store/say";
import type { PageAction } from "../page-ask/PageAnswers";
import { reminderWhen } from "./reminder-words";
import { meetingName, startOf } from "../calendar";
import { isCold } from "../rolodex";

export interface PageFacts {
  page: RolodexPage;
  short: string;
  reminder: PersonReminder | null;
  meeting: CalendarMeeting | null;
  now: number;
  zone: string | undefined;
}

export interface PageMoves {
  cancelReminder: () => void;
  doIt: (what: string) => void;
  openMeeting: (m: CalendarMeeting) => void;
}

const SAID = {
  "Do it": { effect: "changes", doing: "Handing it to Atlas" },
  "Open the meeting": { effect: "goes", doing: "Opening the meeting" },
  "Draft a check-in": { effect: "goes", doing: "Drafting a check-in" },
} as const satisfies Record<string, SaidAs>;

const mainMove = (label: keyof typeof SAID, run: () => void): LineAct => ({
  label,
  run,
  primary: true,
  ...SAID[label],
});

const headerAction = (label: keyof typeof SAID, run: () => void): PageAction => ({
  label,
  run,
  ...SAID[label],
});

type Line = { text: ReactNode | null; acts: LineAct[]; action?: PageAction };

export function pageLine(facts: PageFacts, moves: PageMoves): Line {
  const { page, short, reminder, meeting, now, zone } = facts;
  const { entry } = page;
  const live = page.owes.filter((owed) => !owed.lapsed);
  const yours = live.find((owed) => owed.who === "user");
  const lapsed = page.owes.find((owed) => owed.who === "user" && owed.lapsed);

  const action = yours
    ? headerAction("Do it", () => moves.doIt(yours.what))
    : lapsed || isCold(entry, now, zone)
      ? headerAction("Draft a check-in", () => moves.doIt("Draft a check-in"))
      : undefined;

  if (entry.left_out) {
    return {
      text: (
        <>
          <b>Left out of every draft:</b>{" "}
          {entry.left_out === "them" ? `${short} asked not to be written to` : "as you said"}.
        </>
      ),
      acts: [],
    };
  }
  if (reminder) {
    return {
      text: (
        <>
          <b>Reminder, {reminderWhen(reminder)}:</b> {lower(reminder.what)}.
        </>
      ),
      acts: [{ label: "Cancel the reminder", run: moves.cancelReminder }],
      ...(action !== undefined ? { action } : {}),
    };
  }
  if (meeting) {
    return {
      text: (
        <>
          <b>
            {startOf(meeting) <= now ? "On now" : `Today at ${clockOf(new Date(startOf(meeting)))}`}
            :
          </b>{" "}
          {meetingName(meeting)}.
        </>
      ),
      acts: [mainMove("Open the meeting", () => moves.openMeeting(meeting))],
      ...(action !== undefined ? { action } : {}),
    };
  }
  return { text: null, acts: [], ...(action !== undefined ? { action } : {}) };
}
