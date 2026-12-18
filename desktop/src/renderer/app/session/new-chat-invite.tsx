// An empty new chat's invitation; a press puts its words in the chat's box, unsent.
import { useId } from "react";
import type {
  CodeApprovalMode,
  CodeSessionView,
  StartersTodayResult,
} from "../../../contract/generated";
import { useCodeGitStatus, useCodeSessionSkills } from "../../api/code-sessions";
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
import { repoShortName } from "./CodeWorktreeBar";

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

interface CodeStarter {
  words: string;
  line: string;
  starts: string;
}

const CODE_STARTERS: readonly CodeStarter[] = [
  {
    words: "Review uncommitted diff",
    line: "Audit diff hunks for regressions, edge cases, and missing tests",
    starts: "Review my current uncommitted git diff for bugs, edge cases, and polish.",
  },
  {
    words: "Run tests and checks",
    line: "Run the test suite, diagnose any failure, and fix the root cause",
    starts: "Run the test suite, find any failing test, diagnose the root cause, and fix it.",
  },
  {
    words: "Explain this architecture",
    line: "Map key modules, entry points, and data flow in this repo",
    starts: "Give me a concise tour of this repository's architecture and key entry points.",
  },
  {
    words: "Plan a change",
    line: "Inspect files first and propose an edit plan before changing code",
    starts: "Help me plan the architecture and file changes for ",
  },
];

const APPROVAL_LABELS: Record<CodeApprovalMode, string> = {
  plan: "Plan",
  ask: "Ask",
  auto: "Auto",
};

const baseName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() || path;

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
  const status = useCodeGitStatus(codeSession.session_id).data;
  const skillsQuery = useCodeSessionSkills(codeSession.session_id);
  const files = status?.files ?? [];
  const added = files.reduce((sum, file) => sum + (file.added ?? 0), 0);
  const removed = files.reduce((sum, file) => sum + (file.removed ?? 0), 0);
  const skillCount = skillsQuery.data?.skills?.length ?? 0;
  const groupCount = skillsQuery.data?.categories?.length ?? 0;
  const repoShort = repoShortName(codeSession);
  const worktreeBase = baseName(codeSession.workspace_root);
  const approvalLabel = APPROVAL_LABELS[codeSession.approval_mode] ?? "Ask";
  const targetLabel = codeSession.device_id ? "Connected Mac" : "Local";
  const rawBranch = codeSession.branch || "detached";
  const displayBranch =
    rawBranch.length > 20 && rawBranch.includes("/")
      ? rawBranch.slice(rawBranch.indexOf("/") + 1)
      : rawBranch;
  return (
    <section
      aria-labelledby={headingId}
      className="@container mx-auto flex w-full max-w-[640px] flex-col gap-5 px-5 py-8 text-left"
    >
      <div className="flex items-center gap-3.5">
        <Orb size={short ? 32 : 40} state="idle" />
        <div className="flex min-w-0 flex-col gap-0.5">
          <h2 id={headingId} className="m-0 font-display text-[22px] leading-7 text-ink">
            {repoShort}
            {worktreeBase && worktreeBase !== repoShort && (
              <>
                {" "}
                <span className="font-normal text-ink-3">/ {worktreeBase}</span>
              </>
            )}
          </h2>
          <p className="m-0 text-meta text-ink-3">
            Worktree ready · {targetLabel} sandboxed workspace tools + Code Mode enabled
          </p>
        </div>
      </div>
      <div
        aria-label="Workspace snapshot"
        className="grid w-full grid-cols-2 gap-px overflow-hidden rounded-[10px] border border-hair bg-hair text-left @[540px]:grid-cols-4"
      >
        <div className="flex min-w-0 flex-col gap-0.5 bg-paper-2 px-3 py-2.5">
          <span className="text-faint text-ink-3">Branch</span>
          <span title={rawBranch} className="truncate font-mono text-meta text-ink">
            {displayBranch}
          </span>
        </div>
        <div className="flex min-w-0 flex-col gap-0.5 bg-paper-2 px-3 py-2.5">
          <span className="text-faint text-ink-3">Working tree</span>
          {files.length > 0 ? (
            <span className="truncate font-mono text-meta tabular-nums">
              <span className="text-done">+{added}</span>{" "}
              <span className="text-ink-3">-{removed}</span>{" "}
              <span className="text-ink-2">
                · {files.length} {files.length === 1 ? "file" : "files"}
              </span>
            </span>
          ) : (
            <span className="truncate text-meta text-ink">Clean</span>
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-0.5 bg-paper-2 px-3 py-2.5">
          <span className="text-faint text-ink-3">Repo skills</span>
          <span className="truncate text-meta text-ink">
            {skillsQuery.data
              ? `${skillCount} (${groupCount} ${groupCount === 1 ? "group" : "groups"})`
              : "Ready"}
          </span>
        </div>
        <div className="flex min-w-0 flex-col gap-0.5 bg-paper-2 px-3 py-2.5">
          <span className="text-faint text-ink-3">Mode</span>
          <span className="truncate text-meta text-ink">
            {targetLabel} · {approvalLabel}
          </span>
        </div>
      </div>
      <div className="w-full">
        <span id={tryId} className="sr-only">
          Start with
        </span>
        <ul
          aria-labelledby={tryId}
          className="m-0 grid list-none grid-cols-1 gap-2 p-0 sm:grid-cols-2"
        >
          {CODE_STARTERS.map((one) => (
            <li key={one.words}>
              <button
                type="button"
                data-raw="tile"
                onClick={() => void box?.put(one.starts)}
                className="flex h-full w-full flex-col gap-0.5 rounded-[10px] border border-hair bg-paper px-3.5 py-2.5 text-left transition-colors hover:border-hair-2 hover:bg-paper-2"
              >
                <span className="text-meta font-medium text-ink">{one.words}</span>
                <span className="text-faint text-ink-3">{one.line}</span>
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
