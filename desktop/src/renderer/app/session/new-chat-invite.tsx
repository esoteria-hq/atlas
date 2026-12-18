// An empty new chat's invitation; a press puts its words in the chat's box, unsent.
import { useId } from "react";
import type { CodeSessionView, StartersTodayResult } from "../../../contract/generated";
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
import { clockOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useShortWindow } from "../../lib/use-window-height";
import { useToday } from "../home";
import { useBoxHandles } from "./box-handle";

export interface Invite {
  icon: IconName;
  words: string;
  line: string;
}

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

export const OR_TRY: readonly CanDo[] = [
  { icon: "research", words: "Research a company", starts: "Research " },
  { icon: "mail", words: "Draft an email", starts: "Draft an email to " },
  { icon: "cal", words: "Find a time", starts: "Find a time with " },
  { icon: "people", words: "Build a list", starts: "Build a list of " },
];

const CODE_STARTERS: readonly CanDo[] = [
  {
    icon: "book",
    words: "Explain this repo",
    starts: "Give me a concise tour of this repository's architecture and key entry points.",
  },
  {
    icon: "pen",
    words: "Review uncommitted diff",
    starts: "Review my current uncommitted git diff for bugs, edge cases, and polish.",
  },
  {
    icon: "term",
    words: "Fix a failing test",
    starts: "Run the test suite, find any failing test, diagnose the root cause, and fix it.",
  },
  {
    icon: "layers",
    words: "Plan a change",
    starts: "Help me plan the architecture and file changes for ",
  },
];

interface DayFacts {
  next: { title: string; time: string } | null;
  stops: readonly { title: string }[];
}

/** The first of today's `meetings` not started by `now`; null when none is to come. */
export function nextToCome(
  meetings: readonly { title: string; start: string }[],
  now: number,
): DayFacts["next"] {
  const coming = meetings.find((m) => new Date(m.start).getTime() > now);
  return coming ? { title: coming.title, time: clockOf(new Date(coming.start)) } : null;
}

/** At most two: the next meeting, then the first thing that stops Atlas, then `fallbacks`. */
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

/** The day's written starters; the fixed lines only while Atlas has written none and owes none. */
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

/** A code session's invitation asks what to build, with starters about the attached repo; a
 * plain chat gets the day's invitation. */
export function NewChatInvite({
  codeSession = null,
}: { codeSession?: CodeSessionView | null } = {}) {
  return codeSession ? <CodeInvite codeSession={codeSession} /> : <ChatInvite />;
}

function CodeInvite({ codeSession }: { codeSession: CodeSessionView }) {
  const box = useBoxHandles();
  const short = useShortWindow();
  const headingId = useId();
  const tryId = useId();
  const where = [codeSession.repo, codeSession.branch].filter(Boolean).join(" · ");
  return (
    <section
      aria-labelledby={headingId}
      className="mx-auto flex w-full max-w-[580px] flex-col items-center gap-5 px-5 py-10 text-center"
    >
      <div className={short ? "flex items-center gap-3" : "flex flex-col items-center gap-3.5"}>
        <Orb size={short ? 36 : 72} state="idle" />
        <div className="flex flex-col items-center gap-1">
          <h2 id={headingId} className="m-0 font-display text-[24px] leading-8 text-ink">
            What should we build?
          </h2>
          {where && <p className="m-0 font-mono text-faint text-ink-3">{where}</p>}
        </div>
      </div>
      <div className="w-full">
        <span id={tryId} className="sr-only">
          Start with
        </span>
        <ul
          aria-labelledby={tryId}
          className="m-0 flex list-none flex-wrap justify-center gap-2 p-0"
        >
          {CODE_STARTERS.map((one) => (
            <li key={one.words}>
              <button
                type="button"
                data-raw="chip"
                onClick={() => void box?.put(one.starts)}
                className="flex items-center gap-1.5 rounded-full border border-hair-2 bg-paper-2 px-3 py-1.5 text-meta text-ink-2 transition-colors hover:bg-paper"
              >
                <Icon name={one.icon} size="xs" />
                {one.words}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function ChatInvite() {
  const box = useBoxHandles();
  const short = useShortWindow();
  const today = useToday();
  const now = useNow(60_000);
  const { items } = useNeeds();
  const headingId = useId();
  const dayId = useId();
  const tryId = useId();
  const stops = items
    .filter((need) => need.when === "now" && !need.heldBy)
    .map((need) => ({ title: needWords(need).title }));
  // With the model off, what it wrote gives way to the lines by rule, as Home's door line does.
  const { starters, outOfDate } = useStarters();
  const modelOff = useModelOff();
  const shown = modelOff ? NO_STARTERS : starters;
  const { fromDay, toTry } = chatStarters(shown, {
    next: nextToCome(today.left, now),
    stops,
  });
  const written = new Map(
    [...shown.from_day.map(fromDayChip), ...shown.to_try.map(toTryChip)].map((chip) => [
      chip.ask,
      chip,
    ]),
  );
  const pick = usePlaceReports(STARTERS_PLACE, [...written.values()]);
  const put = (words: string) => void box?.put(words);
  return (
    <section
      aria-labelledby={headingId}
      className="mx-auto flex w-full max-w-[580px] flex-col items-center gap-5 px-5 py-10 text-center"
    >
      <div className={short ? "flex items-center gap-3" : "flex flex-col items-center gap-3.5"}>
        <Orb size={short ? 36 : 72} state="idle" />
        <h2 id={headingId} className="m-0 font-display text-[24px] leading-8 text-ink">
          What should we work on?
        </h2>
      </div>
      {fromDay.length > 0 && (
        <div className="w-full text-left">
          <span id={dayId} className="sr-only">
            From your day
          </span>
          <ul
            aria-labelledby={dayId}
            className="m-0 list-none divide-y divide-hair-2 overflow-hidden rounded-[14px] border border-hair-2 bg-paper-2 p-0 shadow-(--shadow-card)"
          >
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
                  className="flex w-full items-center gap-3 px-4 py-3 text-left transition-colors hover:bg-paper"
                >
                  <Icon name={invite.icon} size="s" className="flex-none text-ink-2" />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-row text-ink">{invite.words}</span>
                    <span className="truncate text-meta text-ink-3">{invite.line}</span>
                  </span>
                  <Icon name="right" size="xs" className="ml-auto flex-none text-ink-3" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="w-full">
        <span id={tryId} className="sr-only">
          Or try
        </span>
        <ul
          aria-labelledby={tryId}
          className="m-0 flex list-none flex-wrap justify-center gap-2 p-0"
        >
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
