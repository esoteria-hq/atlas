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
import type { CodeHome } from "./CodeHome";
import { NewChatSky } from "./NewChatSky";
import { StartTile, StartTiles } from "./start-tile";
import { Plate } from "../../components/plate";
import { OutOfDateNote } from "../../components/out-of-date";
import { useRepZone } from "../../api/settings";
import { clockIn, type Zone } from "../../lib/day-clock";
import { useNow } from "../../lib/use-now";
import { useToday } from "../home";
import { needIcon } from "../needs/need-marks";
import { useBoxHandles } from "./box-handle";

export interface Invite {
  icon: IconName;
  words: string;
  line: string;
  /** Atlas is stopped on it until the user acts. */
  waits?: boolean;
}

export interface CanDo {
  icon: IconName;
  words: string;
  starts: string;
}

const FALLBACKS: readonly Invite[] = [
  {
    icon: "person",
    words: "Who has gone quiet this month?",
    line: "From your mail and People",
  },
  {
    icon: "deals",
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
  /** What stops Atlas, each with the icon it wears everywhere. */
  stops: readonly { title: string; icon: IconName }[];
}

/** The first of today's `meetings` not started by `now`; null when none is to come. */
export function nextToCome(
  meetings: readonly { title: string; start: string }[],
  now: number,
  zone?: Zone,
): DayFacts["next"] {
  const coming = meetings.find((m) => new Date(m.start).getTime() > now);
  return coming ? { title: coming.title, time: clockIn(new Date(coming.start), zone) } : null;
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
      icon: stop.icon,
      waits: true,
      words: `Help me with “${stop.title.replace(/…$/, "")}”`,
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
  waits?: boolean;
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

const TEAMMATE_QUICK_REPLIES: readonly { icon: IconName; label: string; prompt: string }[] = [
  { icon: "repeat", label: "Set up a daily check", prompt: "Set up a daily routine to " },
  { icon: "shield", label: "Here are my standing rules…", prompt: "Here are my standing rules: " },
  {
    icon: "work",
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
    <div className="group flex flex-col items-center justify-center gap-4 text-center">
      <NewChatSky shown />
      <Plate icon="eng" size="l" />
      <h2
        id={headingId}
        className="m-0 font-display text-hero text-ink max-[900px]:text-page-narrow"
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
              className="leaf group flex items-center gap-2.5 rounded-paper-2 py-2 pr-4 pl-2 text-meta font-medium text-ink"
            >
              <Plate icon={one.icon} />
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
    <div
      data-teammate-greeting=""
      className="flex flex-col items-start gap-7 pt-14 max-[900px]:pt-10"
    >
      <div className="max-w-[560px] text-title leading-[1.5] text-ink">
        <p className="m-0">{intro}</p>
        {!teammate.is_primary && (
          <p className="mt-2 mb-0 text-body text-ink-2">
            Tell me any standing rules you want me to remember, or ask me to set up a recurring
            check.
          </p>
        )}
      </div>
      <StartTiles aria-label="Quick replies">
        {TEAMMATE_QUICK_REPLIES.map((item) => (
          <li key={item.label} className="min-w-0">
            <StartTile
              icon={item.icon}
              words={item.label}
              onPick={() => void box?.put(item.prompt)}
            />
          </li>
        ))}
      </StartTiles>
    </div>
  );
}

function ChatInvite() {
  const box = useBoxHandles();
  const today = useToday();
  const zone = useRepZone();
  const now = useNow(60_000);
  const { items } = useNeeds();
  const headingId = useId();
  const dayId = useId();
  const tryId = useId();
  const stops = items
    .filter((need) => need.stops && !need.heldBy)
    .map((need) => ({ title: needWords(need).title, icon: needIcon(need) }));
  // With the model off, what it wrote gives way to the lines by rule, as Home's door line does.
  const { starters, outOfDate } = useStarters();
  const modelOff = useModelOff();
  const shown = modelOff ? NO_STARTERS : starters;
  const { fromDay, toTry } = chatStarters(shown, {
    next: nextToCome(today.left, now, zone),
    stops,
  });
  const written = new Map(
    [...shown.from_day.map(fromDayChip), ...shown.to_try.map(toTryChip)].map((chip) => [
      chip.ask,
      chip,
    ]),
  );
  const pick = usePlaceReports(STARTERS_PLACE, [...written.values()]);
  // A key that says all of what is asked sends it, as Home's do; one that only names it fills the
  // box.
  const put = (words: string) => void box?.put(words);
  const ask = (words: string) => void box?.ask(words);
  return (
    <section
      aria-labelledby={headingId}
      className="mx-auto flex w-full max-w-[580px] flex-col items-center gap-5 px-5 py-10 text-center"
    >
      <h2
        id={headingId}
        className="m-0 font-display text-page text-ink max-[900px]:text-page-narrow"
      >
        What should we work on?
      </h2>
      {fromDay.length > 0 && (
        <div className="w-full text-left">
          <span id={dayId} className="sr-only">
            From your day
          </span>
          <ul
            aria-labelledby={dayId}
            className="m-0 grid list-none grid-cols-2 gap-3 p-0 max-[620px]:grid-cols-1"
          >
            {fromDay.map((invite) => (
              <li key={invite.words} className="min-w-0">
                <StartTile
                  icon={invite.icon}
                  words={invite.words}
                  line={invite.line}
                  fact
                  waits={invite.waits ?? false}
                  onPick={() => {
                    const chip = written.get(invite.words);
                    if (chip) pick(chip, "click", ask);
                    else ask(invite.words);
                  }}
                />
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
                  const say = one.starts === one.words ? ask : put;
                  if (chip) pick(chip, "click", say);
                  else say(one.starts);
                }}
                className="leaf group flex items-center gap-1.5 rounded-[10px] px-3 py-1.5 text-meta text-ink-2"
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
  code = null,
}: {
  centered: boolean;
  /** Code's first page: its repository over the box and its own starts under it. */
  code?: CodeHome | null;
  messages: ReactNode;
  announcer: ReactNode;
  composer: ReactNode;
}) {
  const headingId = useId();
  const tryId = useId();
  const box = useBoxHandles();
  const today = useToday();
  const zone = useRepZone();
  const now = useNow(60_000);
  const { items } = useNeeds();
  const { starters, outOfDate } = useStarters(centered);
  const modelOff = useModelOff();
  const shown = !centered || modelOff ? NO_STARTERS : starters;
  const stops = items
    .filter((need) => need.stops && !need.heldBy)
    .map((need) => ({ title: needWords(need).title, icon: needIcon(need) }));
  const { fromDay } = chatStarters(shown, { next: nextToCome(today.left, now, zone), stops });
  const dayCards: DirectRecommendation[] =
    shown.from_day.length > 0
      ? fromDay
      : dayInvites({ next: nextToCome(today.left, now, zone), stops }, []);
  const cards: DirectRecommendation[] = [
    ...dayCards,
    ...DIRECT_RECOMMENDATIONS.filter(
      // The day's own meeting stands for "my next meeting": one card a job.
      (fallback) =>
        !dayCards.some(
          (card) =>
            card.words === fallback.words || (card.icon === "cal" && fallback.icon === "cal"),
        ),
    ),
  ].slice(0, 3);
  const written = new Map(shown.from_day.map(fromDayChip).map((chip) => [chip.ask, chip]));
  const pick = usePlaceReports(STARTERS_PLACE, centered ? [...written.values()] : []);
  // A key that says all of what is asked sends it, as Home's do; one that only names it fills the
  // box.
  const put = (words: string) => void box?.put(words);
  const ask = (words: string) => void box?.ask(words);

  return (
    <div
      data-centered-new-chat={centered ? "" : undefined}
      className={
        centered
          ? "relative flex min-h-0 flex-1 flex-col items-center justify-center px-6 pb-16 max-[900px]:pb-10"
          : "flex min-h-0 flex-1 flex-col max-[900px]:flex-[1_0_auto]"
      }
    >
      <section
        aria-labelledby={centered ? headingId : undefined}
        className={
          centered
            ? "flex w-full max-w-[720px] flex-col items-center gap-7 max-[900px]:gap-5"
            : "flex min-h-0 flex-1 flex-col max-[900px]:flex-[1_0_auto]"
        }
      >
        <NewChatSky shown={centered} />
        {centered ? (
          <div className="flex flex-col items-center gap-2 text-center">
            <h2
              id={headingId}
              className="m-0 font-display text-hero text-ink max-[900px]:text-page-narrow"
            >
              {code ? "What are we building?" : "What should we work on?"}
            </h2>
            {outOfDate && <OutOfDateNote />}
          </div>
        ) : (
          messages
        )}
        {code?.above ?? null}
        {announcer}
        {composer}
        {code?.below ?? null}
        {centered && !code && (
          <div className="w-full">
            <span id={tryId} className="sr-only">
              Or try
            </span>
            <StartTiles aria-labelledby={tryId}>
              {cards.map((card) => (
                <li key={card.words} className="min-w-0">
                  <StartTile
                    icon={card.icon}
                    words={card.words}
                    line={card.line}
                    fact={dayCards.includes(card)}
                    waits={card.waits ?? false}
                    onPick={() => {
                      const prompt = card.starts ?? card.words;
                      const chip = written.get(card.words);
                      const say = prompt === card.words ? ask : put;
                      if (chip) pick(chip, "click", say);
                      else say(prompt);
                    }}
                  />
                </li>
              ))}
            </StartTiles>
          </div>
        )}
      </section>
    </div>
  );
}
