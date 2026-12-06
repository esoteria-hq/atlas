// Routine starting points: each a full instruction written by the writing-routines recipe (the
// goal with its time of day, who gets the result and where, what happens when nothing is new), read
// afresh against the user's current sources (and anything still to decide) once picked. The list
// shows each by its short description, as the Routines page shows a routine (the user,
// 2026-11-06: a whole instruction there was too much to read). A template Atlas also suggests
// (atlas/store/routine_suggestions.py) goes by the suggestion's name and says its instruction
// after when it runs; tests/store/test_routine_suggestions.py holds the two copies together.

import type { IconName } from "../../components/icon";

export interface RoutineTemplate {
  name: string;
  /** Its mark on the page's chips and ideas. */
  icon: IconName;
  /** What the list says of it: when it runs and what you get, in under three lines. */
  description: string;
  /** The instruction Atlas reads once it is picked. */
  sentence: string;
}

export const TEMPLATES: readonly RoutineTemplate[] = [
  {
    name: "Replies I owe",
    icon: "mail",
    description:
      "Weekdays at 8 am, who's waiting on your reply by email or Slack and what you promised, most urgent first, each with a draft.",
    sentence:
      "Every weekday at 8 am, find the people I work with who wrote to me last, by email or in " +
      "a Slack thread, and are still waiting on my reply, and the promises I made that are " +
      "still open. Skip any I've already handled elsewhere or that already have a draft " +
      "waiting. For each, say who it's from, what they asked for and how long they've waited, " +
      "most urgent first, and draft the reply or follow-through from me where they wrote. " +
      "List them in one short note, and send nothing to anyone yourself. The note comes to me " +
      "as this routine's result, and each draft waits on Approvals for my review. When no one " +
      "is waiting on me and nothing I promised is open, finish quietly without telling me.",
  },
  {
    name: "Meeting prep",
    icon: "cal",
    description:
      "Weekdays at 8 am, a brief on each meeting with people outside your company: who they are, where things stand, what to ask.",
    sentence:
      "Every weekday at 8 am, brief me on each of today's meetings with people outside my " +
      "company: who's attending and their role, our recent emails and calls with them, any open " +
      "deal and where it stands, anything they raised that's still open, and two or three things " +
      "I should ask or push for. The briefs come to me as this routine's result. When I have no " +
      "meetings with people outside my company that day, finish quietly without telling me.",
  },
  {
    name: "Week ahead",
    icon: "list",
    description:
      "Sundays at 6 pm, your coming week day by day: meetings, deadlines, deals closing and anything overdue.",
    sentence:
      "Every Sunday at 6 pm, lay out my coming week day by day: each meeting and who it's with, " +
      "deadlines and follow-ups that fall due, deals expected to close, and anything already " +
      "overdue. Flag clashing meetings and days with no time to prepare. The plan comes to me as " +
      "this routine's result. When the coming week has nothing on it, send me one line saying so.",
  },
  {
    name: "Pipeline recap",
    icon: "trend",
    description:
      "Mondays at 8 am, what changed in your pipeline last week: deals moved, won or lost, and the ones that slipped.",
    sentence:
      "Every Monday at 8 am, recap last week's pipeline: deals that moved stage, deals won or " +
      "lost and why, new deals added, and total pipeline value against the week before. Call out " +
      "deals that slipped their close date or went the whole week without contact. The recap " +
      "comes to me as this routine's result. When no deal changed last week, send me one line " +
      "saying so.",
  },
  {
    name: "Deals gone quiet",
    icon: "trend",
    description:
      "Fridays at 4 pm, your open deals with no contact in 14 days, each with its next step and a draft follow-up.",
    sentence:
      "Every Friday at 4 pm, find my open deals with no email, call or meeting in the last 14 " +
      "days. For each, give the last contact, the next step we agreed, and the deal's value and " +
      "close date, then draft a short follow-up I can review and send. The list comes to me as " +
      "this routine's result, and each draft waits for my approval. When no open deal has gone " +
      "quiet, finish quietly without telling me.",
  },
  {
    name: "Customer check-ins",
    icon: "people",
    description:
      "On the 1st of each month, customers you haven't talked to in 30 days, most valuable first, with a reason to reach out.",
    sentence:
      "On the 1st of every month at 9 am, list the customers I haven't talked to in 30 days or " +
      "more, most valuable first. For each, say when we last spoke and what about, any open deal " +
      "or renewal date coming up, and one good reason to reach out now. The list comes to me as " +
      "this routine's result. When I've talked to every customer in the last 30 days, finish " +
      "quietly without telling me.",
  },
  {
    name: "Overnight prospecting",
    icon: "target",
    description:
      "Weekdays at 3 am, new people worth reaching out to, each researched, with a draft email ready by morning. Nothing is sent.",
    sentence:
      "Every weekday at 3 am, while I sleep, find new people worth reaching out to who look " +
      "like the customers I already sell to: my clients and open deals in the Rolodex, and in " +
      "my CRM if one is connected. Skip anyone already in the Rolodex or my CRM, anyone I've " +
      "left out and anyone I've written to before. Research each one: their role, their " +
      "company and one recent, specific reason to write now, with its source. Draft a short " +
      "first email from me to each, built on that reason, so the drafts are ready by morning. " +
      "Send nothing to anyone yourself. The list comes to me as this routine's result, and " +
      "each draft waits for my review. When you find no one new worth writing to, finish " +
      "quietly without telling me.",
  },
  {
    name: "Account news",
    icon: "eye",
    description:
      "Mondays at 7 am, what's new at your key accounts since last week: posts by their leaders, talks they gave, company news.",
    sentence:
      "Every Monday at 7 am, check my key accounts, the companies where I have an open deal or " +
      "that are my clients, for anything new since the last run: posts by their leaders, talks " +
      "they gave, and company news such as funding, launches, leadership changes or hiring for " +
      "a new initiative. Keep only items published since the last run, each with its date, its " +
      "source link and one line on what it means for our work with them, grouped by account, " +
      "newest first. Read only; draft nothing. The news comes to me as this routine's result. " +
      "When nothing is new at any of my accounts, finish quietly without telling me.",
  },
  {
    name: "Manager 1:1 prep",
    icon: "people",
    description:
      "The morning of your 1:1 with your manager, what changed in your deals and what you promised last time.",
    sentence:
      "Every weekday at 7 am, check whether I have my regular one-on-one with my manager " +
      "today. If I do, prepare me for it: what changed in my deals since our last one-on-one " +
      "(moved, stalled, won, lost or new), and what I promised my manager last time, with " +
      "where each promise stands now. Read only; draft nothing. The prep comes to me as this " +
      "routine's result. When I have no one-on-one with my manager today, finish quietly " +
      "without telling me.",
  },
  {
    name: "Companies to contact this week",
    icon: "sales",
    description:
      "Mondays at 8 am, the companies most worth contacting this week, ranked, with why now and who to contact.",
    sentence:
      "Every Monday at 8 am, rank the companies most worth contacting this week, from the " +
      "Rolodex and my CRM if one is connected: accounts with fresh news or buying signals, " +
      "deals that need a push, and good-fit companies we haven't talked to lately. For each, " +
      "give one line on why now, with its source, and who to contact there. Read only; draft " +
      "nothing. The ranked list comes to me as this routine's result. When no company stands " +
      "out this week, send me one line saying so.",
  },
];
