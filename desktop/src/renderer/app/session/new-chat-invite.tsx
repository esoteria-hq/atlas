// An empty new chat's invitation; a press puts its words in the chat's box, unsent.
import { type ReactNode, useId } from "react";
import type {
  CodeSessionView,
  StartersTodayResult,
  TeammateView,
} from "../../../contract/generated";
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
    line: "From your mail and People",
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

interface DirectRecommendation {
  icon: IconName;
  words: string;
  line: string;
  starts?: string;
}

const DIRECT_RECOMMENDATIONS: readonly DirectRecommendation[] = [
  {
    icon: "cal",
    words: "Prep for my next meeting",
    line: "Pull attendees, recent threads, and open items",
  },
  {
    icon: "mail",
    words: "Catch up on email",
    line: "Summarize what actually needs a reply today",
  },
  {
    icon: "research",
    words: "Research a company",
    line: "Build a crisp brief before outreach or a call",
    starts: "Research ",
  },
];

const CODE_STARTERS: readonly CanDo[] = [
  {
    icon: "research",
    words: "Explain this codebase",
    starts: "Explain the architecture of this codebase and where the main entry points live.",
  },
  {
    icon: "file",
    words: "Review my recent changes",
    starts: "Review my recent changes and call out any bugs or edge cases.",
  },
  {
    icon: "term",
    words: "Find and fix a bug",
    starts: "Help me track down and fix a bug: ",
  },
];

const TEAMMATE_QUICK_REPLIES: readonly { label: string; prompt: string }[] = [
  { label: "Set up a daily check", prompt: "Set up a daily routine to " },
  { label: "Here are my standing rules…", prompt: "Here are my standing rules: " },
  {
    label: "Check my open work right now",
    prompt: "Check my open work right now and summarize what needs attention.",
  },
];

/** A code session's invitation asks what to build, with starters about the attached repo; a
 * teammate gets its first greeting bubble; a plain chat gets the day's invitation. */
export function NewChatInvite({
  codeSession = null,
  teammate = null,
}: {
  codeSession?: CodeSessionView | null;
  teammate?: TeammateView | null;
} = {}) {
  if (codeSession) return <CodeInvite />;
  if (teammate) return <TeammateGreeting teammate={teammate} />;
  return <ChatInvite />;
}

export function CodeHomeHero({ headingId }: { headingId?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 text-center">
      <span
        aria-hidden="true"
        className="grid size-8 flex-none place-items-center rounded-[10px] border border-hair bg-paper-2 font-mono text-faint font-medium text-ink"
      >
        {"</>"}
      </span>
      <h2
        id={headingId}
        className="m-0 font-display text-[26px] leading-[1.15] tracking-[-0.02em] text-ink"
      >
        What are we building?
      </h2>
    </div>
  );
}

export function CodeStarters() {
  const tryId = useId();
  const box = useBoxHandles();
  return (
    <div className="w-full">
      <span id={tryId} className="sr-only">
        Start with
      </span>
      <ul aria-labelledby={tryId} className="m-0 flex list-none flex-wrap justify-center gap-2 p-0">
        {CODE_STARTERS.map((one) => (
          <li key={one.words}>
            <button
              type="button"
              data-raw="chip"
              onClick={() => void box?.put(one.starts)}
              className="flex items-center gap-1.5 rounded-full border border-hair-2 bg-paper-2 px-3.5 py-1.5 text-meta font-medium text-ink-2 transition-colors hover:border-hair hover:bg-paper hover:text-ink"
            >
              <Icon name={one.icon} size="xs" />
              {one.words}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function CodeInvite() {
  const headingId = useId();
  return (
    <section
      aria-labelledby={headingId}
      className="mx-auto flex w-full max-w-[620px] flex-col items-center justify-center gap-5 px-6 py-10 text-center"
    >
      <CodeHomeHero headingId={headingId} />
      <CodeStarters />
    </section>
  );
}

/** First greeting bubble from a newly created or fresh Teammate, with composer at the foot. */
function TeammateGreeting({ teammate }: { teammate: TeammateView }) {
  const box = useBoxHandles();
  const desc = teammate.description.trim();
  const roleSentence = desc ? (/[.!?]$/.test(desc) ? desc : `${desc}.`) : "";
  const intro = teammate.is_primary
    ? `Hi! I'm ${teammate.name}. Tell me what you want me to keep an eye on, ask me to set up a routine, or rename me anytime right here in chat.`
    : roleSentence
      ? `Hi! I'm ${teammate.name}. ${roleSentence}`
      : `Hi! I'm ${teammate.name}, ready to help whenever you need me.`;

  return (
    <div data-teammate-greeting="" className="flex flex-col items-start gap-2.5 pt-2">
      <div className="max-w-[82%] rounded-[18px] rounded-bl-[6px] bg-bubble-atlas px-4 py-3 text-body leading-relaxed text-ink">
        <p className="m-0">{intro}</p>
        {!teammate.is_primary && (
          <p className="mt-2 mb-0 text-ink-2">
            Tell me any standing rules you want me to remember, or ask me to set up a recurring
            check.
          </p>
        )}
      </div>
      <ul aria-label="Quick replies" className="m-0 flex list-none flex-wrap gap-1.5 p-0">
        {TEAMMATE_QUICK_REPLIES.map((item) => (
          <li key={item.label}>
            <button
              type="button"
              data-raw="chip"
              onClick={() => void box?.put(item.prompt)}
              className="rounded-full border border-hair bg-paper px-3 py-1 text-meta font-medium text-ink-2 transition-colors hover:border-ink/30 hover:bg-paper-2 hover:text-ink"
            >
              {item.label}
            </button>
          </li>
        ))}
      </ul>
    </div>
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

/** Keeps the session's composer mounted at the same tree slot across centered-new-chat and active
 * thread layouts so focus, draft text, and toolbar menus survive the first message cleanly. */
export function DirectNewChatFrame({
  centered,
  messages,
  announcer,
  composer,
}: {
  centered: boolean;
  messages: ReactNode;
  announcer: ReactNode;
  composer: ReactNode;
}) {
  const headingId = useId();
  const tryId = useId();
  const box = useBoxHandles();
  const today = useToday();
  const now = useNow(60_000);
  const { items } = useNeeds();
  const { starters, outOfDate } = useStarters(centered);
  const modelOff = useModelOff();
  const shown = !centered || modelOff ? NO_STARTERS : starters;
  const stops = items
    .filter((need) => need.when === "now" && !need.heldBy)
    .map((need) => ({ title: needWords(need).title }));
  const { fromDay } = chatStarters(shown, { next: nextToCome(today.left, now), stops });
  const dayCards: DirectRecommendation[] =
    shown.from_day.length > 0
      ? fromDay
      : dayInvites({ next: nextToCome(today.left, now), stops }, []);
  const cards: DirectRecommendation[] = [
    ...dayCards,
    ...DIRECT_RECOMMENDATIONS.filter(
      (fallback) => !dayCards.some((card) => card.words === fallback.words),
    ),
  ].slice(0, 3);
  const written = new Map(shown.from_day.map(fromDayChip).map((chip) => [chip.ask, chip]));
  const pick = usePlaceReports(STARTERS_PLACE, centered ? [...written.values()] : []);
  const put = (words: string) => void box?.put(words);

  return (
    <div
      data-centered-new-chat={centered ? "" : undefined}
      className={
        centered
          ? "flex min-h-0 flex-1 flex-col items-center justify-center px-6 pb-14"
          : "flex min-h-0 flex-1 flex-col max-[900px]:flex-[1_0_auto]"
      }
    >
      <section
        aria-labelledby={centered ? headingId : undefined}
        className={
          centered
            ? "flex w-full max-w-[680px] flex-col items-center gap-5"
            : "flex min-h-0 flex-1 flex-col max-[900px]:flex-[1_0_auto]"
        }
      >
        {centered ? (
          <div className="flex flex-col items-center gap-2 text-center">
            <div className="flex items-center gap-3">
              <Orb size={30} state="idle" />
              <h2
                id={headingId}
                className="m-0 font-display text-[26px] leading-[1.15] tracking-[-0.02em] text-ink"
              >
                What should we work on?
              </h2>
            </div>
            {outOfDate && <OutOfDateNote />}
          </div>
        ) : (
          messages
        )}
        {announcer}
        {composer}
        {centered && (
          <div className="w-full">
            <span id={tryId} className="sr-only">
              Or try
            </span>
            <ul
              aria-labelledby={tryId}
              className="m-0 grid list-none grid-cols-3 gap-2.5 p-0 max-[700px]:grid-cols-1"
            >
              {cards.map((card) => (
                <li key={card.words} className="min-w-0">
                  <button
                    type="button"
                    data-raw="row"
                    onClick={() => {
                      const prompt = card.starts ?? card.words;
                      const chip = written.get(card.words);
                      if (chip) pick(chip, "click", put);
                      else put(prompt);
                    }}
                    className="flex h-full w-full items-start gap-2.5 rounded-[14px] border border-hair-2 bg-paper-2 px-3.5 py-3 text-left transition-colors hover:border-hair hover:bg-paper"
                  >
                    <span
                      aria-hidden="true"
                      className="mt-0.5 grid size-6 flex-none place-items-center rounded-[6px] border border-hair bg-paper text-ink-2"
                    >
                      <Icon name={card.icon} size="xs" />
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                      <span className="line-clamp-1 text-meta font-medium text-ink">
                        {card.words}
                      </span>
                      <span className="line-clamp-2 text-faint leading-snug text-ink-3">
                        {card.line}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}
