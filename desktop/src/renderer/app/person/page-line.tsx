// A Rolodex page's Atlas line: the first of what is due with them, from the page's top block.
import type { ReactNode } from "react";
import type { Meeting } from "../../api/meetings";
import type { PersonReminder } from "../../api/person";
import type { RolodexPage } from "../../api/rolodex-pages";
import type { LineAct } from "../../components/page";
import { clockOf, inSentence } from "../../lib/time";
import { lower } from "../../lib/words";
import type { SaidAs } from "../../store/say";
import { reminderWhen } from "./reminder-words";
import { meetingName, startOf } from "../calendar";
import { dayOf, dueWords, isCold } from "../rolodex";

export interface PageFacts {
  page: RolodexPage;
  short: string;
  reminder: PersonReminder | null;
  meeting: Meeting | null;
  now: number;
  zone: string | undefined;
}

export interface PageMoves {
  cancelReminder: () => void;
  doIt: (what: string) => void;
  openMeeting: (m: Meeting) => void;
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

type Line = { text: ReactNode | null; acts: LineAct[] };

const owedWords = (what: string, due: string | null, now: number, zone: string | undefined) => {
  const when = due ? dueWords(due, now, zone) : null;
  return `${what}${when ? `, ${when}` : ""}`;
};

export function pageLine(facts: PageFacts, moves: PageMoves): Line {
  const { page, short, reminder, now } = facts;
  const { entry } = page;
  const live = page.owes.filter((owed) => !owed.lapsed);
  const yours = live.find((owed) => owed.who === "user");
  const theirs = live.find((owed) => owed.who === "them");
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
    };
  }
  if (yours) {
    return {
      text: (
        <>
          <b>Next:</b> {owedWords(yours.what, yours.due, now, facts.zone)}.
        </>
      ),
      acts: [mainMove("Do it", () => moves.doIt(yours.what))],
    };
  }
  return laterLine(
    facts,
    moves,
    theirs ? owedWords(theirs.what, theirs.due, now, facts.zone) : null,
  );
}

function laterLine(facts: PageFacts, moves: PageMoves, theirs: string | null): Line {
  const { page, short, meeting, now, zone } = facts;
  const { entry } = page;
  const lapsed = page.owes.find((owed) => owed.who === "user" && owed.lapsed);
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
    };
  }
  if (lapsed) {
    return {
      text: (
        <>
          <b>Quiet since {inSentence(dayOf(entry.last_touch, now, zone))}.</b> Still open from then:{" "}
          {lower(lapsed.what)}.
        </>
      ),
      acts: [mainMove("Draft a check-in", () => moves.doIt("Draft a check-in"))],
    };
  }
  if (isCold(entry, now, zone)) {
    return {
      text: (
        <>
          <b>
            {short} has been quiet since {inSentence(dayOf(entry.last_touch, now, zone))}.
          </b>
        </>
      ),
      acts: [mainMove("Draft a check-in", () => moves.doIt("Draft a check-in"))],
    };
  }
  if (theirs) {
    return {
      text: (
        <>
          <b>Waiting on {short}:</b> {theirs}.
        </>
      ),
      acts: [],
    };
  }
  if (entry.waiting_on_user)
    return { text: `${short} wrote last and is waiting on you.`, acts: [] };
  const last = inSentence(dayOf(entry.last_touch, now, zone));
  return {
    text: last ? `Last in touch ${last}.` : null,
    acts: [],
  };
}
