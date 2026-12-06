// A Rolodex page's Atlas line (old Atlas apps/desktop/src/renderer/views/atlas/PersonScreen.tsx),
// from the page's top block: the first of what is due with them. Someone left out of every draft;
// a reminder the user set; what the user owes them, to hand to Atlas; a meeting with them today;
// gone quiet, with a check-in to draft; what they owe the user; that they wait on the user; else
// when they were last in touch. What is owed counts only while it hasn't lapsed (the engine's
// word: weeks of quiet with no due date ahead); a lapsed step of the user's is said as the past,
// with a check-in to draft, never handed to Atlas as if it were still live (ESO-177).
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
  /** How the line names them: a person's first name, a company's name. */
  short: string;
  reminder: PersonReminder | null;
  /** A meeting with them today that hasn't ended. */
  meeting: Meeting | null;
  now: number;
  /** The user's time zone, whose calendar quiet days are counted on. */
  zone: string | undefined;
}

export interface PageMoves {
  cancelReminder: () => void;
  /** Hands something to Atlas to do about them: what the user owes, or a check-in. */
  doIt: (what: string) => void;
  openMeeting: (m: Meeting) => void;
}

/** What each of the line's main moves does said, as the capsule and its countdown say it: handing
 * a promise over waits out an Undo; opening and drafting go at once. */
const SAID = {
  "Do it": { effect: "changes", doing: "Handing it to Atlas" },
  "Open the meeting": { effect: "goes", doing: "Opening the meeting" },
  "Draft a check-in": { effect: "goes", doing: "Drafting a check-in" },
} as const satisfies Record<string, SaidAs>;

/** The line's main move: its words, said or clicked. */
const mainMove = (label: keyof typeof SAID, run: () => void): LineAct => ({
  label,
  run,
  primary: true,
  ...SAID[label],
});

/** `text: null`: the page has nothing to say, and draws no line (R52). */
type Line = { text: ReactNode | null; acts: LineAct[] };

/** "send pricing, due Oct 12". */
const owedWords = (what: string, due: string | null, now: number) => {
  const when = due ? dueWords(due, now) : null;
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
          <b>Next:</b> {owedWords(yours.what, yours.due, now)}.
        </>
      ),
      acts: [mainMove("Do it", () => moves.doIt(yours.what))],
    };
  }
  return laterLine(facts, moves, theirs ? owedWords(theirs.what, theirs.due, now) : null);
}

/** With nothing the user owes that is still live: a meeting today, a lapsed step or gone quiet,
 * what they owe, waiting on the user, else the last touch. */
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
  // Gone quiet: the check-in the Rolodex offered leads here too.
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
