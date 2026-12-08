// An empty new chat's invitation; a press puts its words in the chat's box, unsent.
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
import { useBoxHandles, useStarterHint } from "./box-handle";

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

const ASK_OPENING =
  /^(?:i|we|you|can|could|would|will|should|help|please|tell|show|what|which|when|where|who|why|how|find|research|draft|build|compare|summarize|review|send|write|make|give|list|check|plan|book|schedule|explain|open|search|add|update|delete|call|cancel|text|email|contact|invite|meet|stop|start)\b/iu;
const REPLY_WORD = /^(?:yes|no|ok|okay|sure|maybe|thanks|hi|hello|hey)$/iu;
const NAME_WORD = /^\p{Lu}[\p{L}\p{M}\p{N}'’-]+$/u;
const ORGANIZATION_END = /^(?:Labs|Studio|Group|Systems|Inc|Ltd|LLC|Corp)$/u;
const LIST_SUBJECT = /^(?:[1-9]\d*|local|nearby|top) (?:[\p{Ll}\p{M}-]+ ){0,3}[\p{Ll}\p{M}-]+s$/u;

function fitsStarter(subject: string, opening: string): boolean {
  const words = subject.split(/[ \t]+/u);
  if (ASK_OPENING.test(subject) || REPLY_WORD.test(words[0] ?? "")) return false;
  if (opening === "build a list of" && LIST_SUBJECT.test(subject)) return true;
  if (!words.every((word) => NAME_WORD.test(word))) return false;
  if (words.length === 1) return true;
  if (words.length <= 4 && ORGANIZATION_END.test(words.at(-1) ?? "")) return true;
  return words.length === 2 && (opening === "find a time with" || opening === "draft an email to");
}

function usesOpening(draft: string, opening: string): boolean {
  return (
    draft === opening || (draft.startsWith(opening) && /^\s/u.test(draft.slice(opening.length)))
  );
}

function withStarter(draft: string, starter: CanDo, offered: readonly CanDo[]): string | null {
  const fragment = draft.trim();
  if (!fragment) return starter.starts;
  if (/[\r\n\u2028\u2029]|[.!?…。！？]$/u.test(fragment)) return null;

  const opening = starter.starts.trim().toLowerCase();
  const lower = fragment.toLowerCase();
  const already = usesOpening(lower, opening);
  const another = [...offered, ...OR_TRY].some(({ starts }) => {
    const other = starts.trim().toLowerCase();
    return (
      other !== opening && (!already || other.length > opening.length) && usesOpening(lower, other)
    );
  });
  if (another) return null;
  if (already) {
    const subject = fragment.slice(starter.starts.trim().length).trimStart();
    return !subject || fitsStarter(subject, opening) ? draft : null;
  }
  return fitsStarter(fragment, opening) ? `${starter.starts}${draft}` : null;
}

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
  const blocked = useStarterHint(box);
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
                onClick={() =>
                  box?.tryStarter(one.words, (draft) => withStarter(draft, one, toTry))
                }
                className="flex items-center gap-1.5 rounded-full border border-hair-2 bg-paper-2 px-3 py-1.5 text-meta text-ink-2 transition-colors hover:bg-paper"
              >
                <Icon name={one.icon} size="xs" />
                {one.words}
              </button>
            </li>
          ))}
        </ul>
        <p role="status" className={blocked ? "m-0 text-meta text-ink-3" : "sr-only"}>
          {blocked?.because === "files"
            ? `Remove the attached files to use ${blocked.chip}.`
            : blocked && `${blocked.chip} needs an empty box.`}
        </p>
      </div>
      {outOfDate && <OutOfDateNote />}
    </section>
  );
}
