// An empty new chat invites the user in (the user's ruling, 2026-11-17, option D of the new-chat
// prototype): the orb, "What should we work on?" and the key to say it; at most two things from
// their day, then four things Atlas can do. A press puts its words in the chat's box, unsent
// (box-handle.ts): the user reads them and sends. Both are the day's starters Atlas wrote ahead
// (`starters.today`, .scratch/personal-suggestions/spec.md, decision 6) once it has; until then
// the next meeting that has not started first, then what stops Atlas, and the fixed lines only
// when none will come (the model off, nothing written and nothing owed), never while Atlas writes
// or owes them. Where Atlas wrote none from the day, the meeting and the stop stand alone.
import { useId } from "react";
import type { StartersTodayResult } from "../../../contract/generated";
import { useNeeds, needWords } from "../../api/needs";
import { useModelOff } from "../../api/health";
import {
  fromDayChip,
  NO_STARTERS,
  STARTERS_PLACE,
  toTryChip,
  useStarters,
} from "../../api/starters";
import { usePlaceReports } from "../../api/suggestion-reports";
import { Icon, type IconName } from "../../components/icon";
import { Orb } from "../../components/orb/Orb";
import { OutOfDateNote } from "../../components/out-of-date";
import { Keycap } from "../../components/ui/keycap";
import { useComposeKey } from "../../lib/compose-key";
import { clockOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useShortWindow } from "../../lib/use-window-height";
import { useToday } from "../home";
import { useBoxHandles } from "./box-handle";

/** One thing to start with: its words, which go in the box, and the line under them saying
 * where it came from. */
export interface Invite {
  icon: IconName;
  words: string;
  line: string;
}

/** One thing Atlas can do: its name, and the start of the words it puts in the box. */
export interface CanDo {
  icon: IconName;
  words: string;
  starts: string;
}

const FALLBACKS: readonly Invite[] = [
  {
    icon: "clock",
    words: "Who has gone quiet this month?",
    line: "From your mail and the Rolodex",
  },
  {
    icon: "trend",
    words: "What moved in my pipeline this week?",
    line: "Deals won, lost and slipping",
  },
];

/** Four things Atlas can do, each the start of an ask the user finishes. */
export const OR_TRY: readonly CanDo[] = [
  { icon: "research", words: "Research a company", starts: "Research " },
  { icon: "mail", words: "Draft an email", starts: "Draft an email to " },
  { icon: "cal", words: "Find a time", starts: "Find a time with " },
  { icon: "people", words: "Build a list", starts: "Build a list of " },
];

/** What the day holds by rule: the next meeting that has not started and what stops Atlas. */
interface DayFacts {
  next: { title: string; time: string } | null;
  stops: readonly { title: string }[];
}

/** The first of `meetings` (today's, in order) that has not started by `now`, as the row by rule
 * names it; null when none is to come. A meeting under way is never "your next meeting". */
export function nextToCome(
  meetings: readonly { title: string; start: string }[],
  now: number,
): DayFacts["next"] {
  const coming = meetings.find((m) => new Date(m.start).getTime() > now);
  return coming ? { title: coming.title, time: clockOf(new Date(coming.start)) } : null;
}

/** At most two things from the user's day: their next meeting first, then the first thing that
 * stops Atlas, then `fallbacks` (the two that read their mail and pipeline). */
export function dayInvites(
  { next, stops }: DayFacts,
  fallbacks: readonly Invite[] = FALLBACKS,
): Invite[] {
  const fromDay: Invite[] = [];
  if (next)
    fromDay.push({
      icon: "cal",
      words: `Prep me for ${next.title}`,
      line: `Your next meeting, at ${next.time}`,
    });
  const stop = stops[0];
  if (stop)
    fromDay.push({
      icon: "lock",
      words: `Help me with “${stop.title}”`,
      line: "Atlas is stopped on it",
    });
  return [...fromDay, ...fallbacks].slice(0, 2);
}

/** What a new chat offers: the starters Atlas wrote for the day, each part by rule where it has
 * none; the fixed lines only while Atlas has written none and owes none (it isn't writing them and
 * no call waits out an interval), so they never show before Atlas's own. */
export function chatStarters(
  starters: StartersTodayResult,
  day: DayFacts,
): { fromDay: Invite[]; toTry: readonly CanDo[] } {
  const written = starters.from_day.map(({ icon, words, line }) => ({ icon, words, line }));
  const toTry = starters.to_try.map(({ icon, label, starts }) => ({ icon, words: label, starts }));
  const coming = starters.written || starters.preparing || starters.again_in != null;
  return {
    fromDay: written.length ? written.slice(0, 2) : dayInvites(day, coming ? [] : FALLBACKS),
    toTry: toTry.length ? toTry.slice(0, 4) : OR_TRY,
  };
}

export function NewChatInvite() {
  const box = useBoxHandles();
  const short = useShortWindow();
  const key = useComposeKey();
  const today = useToday();
  const now = useNow(60_000);
  const { items } = useNeeds();
  const headingId = useId();
  const dayId = useId();
  const tryId = useId();
  // What stops Atlas, as Home's Stopping Atlas counts it: never a card a blocker holds (R70).
  const stops = items
    .filter((need) => need.when === "now" && !need.heldBy)
    .map((need) => ({ title: needWords(need).title }));
  // With the model off, what it wrote gives way to the lines by rule, as Home's door line does
  // (R31).
  const { starters, outOfDate } = useStarters();
  const modelOff = useModelOff();
  const shown = modelOff ? NO_STARTERS : starters;
  const { fromDay, toTry } = chatStarters(shown, {
    next: nextToCome(today.left, now),
    stops,
  });
  // Only what Atlas wrote is reported, shown once a visit and picked by click; never the lines by
  // rule or the fixed ones.
  const written = new Map(
    [...shown.from_day.map(fromDayChip), ...shown.to_try.map(toTryChip)].map((chip) => [
      chip.ask,
      chip,
    ]),
  );
  const pick = usePlaceReports(STARTERS_PLACE, [...written.values()]);
  // The box takes focus as it takes the words.
  const put = (words: string) => void box?.put(words);
  return (
    <section
      aria-labelledby={headingId}
      className="mx-auto flex w-full max-w-[580px] flex-col items-center gap-4 px-5 py-8 text-center"
    >
      <div className={short ? "flex items-center gap-3" : "flex flex-col items-center gap-4"}>
        <Orb size={short ? 36 : 72} state="idle" />
        <h2 id={headingId} className="m-0 font-display text-[24px] leading-8 text-ink">
          What should we work on?
        </h2>
      </div>
      {key && (
        <p className="m-0 flex flex-wrap items-center justify-center gap-1.5 text-meta text-ink-3">
          <span>{key.how}</span>
          {key.caps.map((cap) => (
            <Keycap key={cap}>{cap}</Keycap>
          ))}
          <span>and say it</span>
        </p>
      )}
      {fromDay.length > 0 && (
        <div className="flex w-full flex-col gap-2 text-left">
          <span id={dayId} className="text-faint text-ink-3">
            From your day
          </span>
          <ul aria-labelledby={dayId} className="m-0 flex list-none flex-col gap-2 p-0">
            {fromDay.map((invite) => (
              <li key={invite.words}>
                <button
                  type="button"
                  data-raw="row"
                  onClick={() => {
                    const chip = written.get(invite.words);
                    if (chip) pick(chip, "click", put);
                    else put(invite.words);
                  }}
                  className="flex w-full items-center gap-3 rounded-[10px] border border-hair-2 bg-paper-2 px-3.5 py-2.5 text-left transition-colors hover:bg-paper"
                >
                  <Icon name={invite.icon} size="s" className="flex-none text-ink-2" />
                  <span className="flex min-w-0 flex-col">
                    <span className="truncate text-row text-ink">{invite.words}</span>
                    <span className="truncate text-meta text-ink-3">{invite.line}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex w-full flex-col gap-2 text-left">
        <span id={tryId} className="text-faint text-ink-3">
          Or try
        </span>
        <ul aria-labelledby={tryId} className="m-0 flex list-none flex-wrap gap-2 p-0">
          {toTry.map((one) => (
            <li key={one.words}>
              <button
                type="button"
                data-raw="chip"
                onClick={() => {
                  const chip = written.get(one.starts);
                  if (chip) pick(chip, "click", put);
                  else put(one.starts);
                }}
                className="flex items-center gap-1.5 rounded-full border border-hair-2 bg-paper-2 px-3 py-1.5 text-meta text-ink-2 transition-colors hover:bg-paper"
              >
                <Icon name={one.icon} size="xs" />
                {one.words}
              </button>
            </li>
          ))}
        </ul>
      </div>
      {outOfDate && <OutOfDateNote />}
    </section>
  );
}
