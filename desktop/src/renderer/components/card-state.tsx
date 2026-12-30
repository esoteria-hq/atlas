// A card's state once the user has done their part: the pill at the right of its top line and the
// one line of why under its heading.
import { cn } from "../lib/utils";
import { CardFolded } from "./card-details";
import { Icon, type IconName } from "./icon";

/** How a card stands once the user has done their part; `handed` claims neither that it went nor
 * that it didn't. */
export type CardStateTone = "working" | "success" | "failure" | "stopped" | "quiet" | "handed";

/** A card's state: its pill's tone and word, why (the engine's words, the line under its heading),
 * and once failed, the reason when that line is the engine's own sentence. */
export interface CardState {
  tone: CardStateTone;
  word: string;
  why?: string | null;
  reason?: string | null;
}

export type SettledTone = Exclude<CardStateTone, "working">;

/** Each state's icon and colours: every state says its word beside its icon, never colour alone. */
export const STATE_LOOK: Record<CardStateTone, { icon: IconName; className: string }> = {
  working: { icon: "clock", className: "bg-paper-3 text-ink-2" },
  success: { icon: "check", className: "bg-paper-3 text-ink-2" },
  failure: { icon: "alert", className: "bg-paper-3 text-warn" },
  stopped: { icon: "pause", className: "bg-paper-3 text-ink-2" },
  quiet: { icon: "x", className: "bg-paper text-answer" },
  handed: { icon: "hand", className: "bg-paper-3 text-ink-2" },
};

/** A card's money as its pill says it: its figure and its word ("$14,000", "to earn"), or Answer
 * alone. */
export interface PillWorth {
  amount?: string;
  word: string;
}

/** What a card's pill says, decided here for every card, its row on Needs you and Home, and the
 * card opened: the one thing the user needs now. A card Atlas
 * works on, or that stopped, failed, paused or closed, says its state alone ("Paused ·
 * Answer" reads as "you must answer"); one that went says its state and its money ("Sent ·
 * $14,000 to earn", "Sent · Answer"); one waiting says its tag, a figure, else
 * Answer (the user kept Answer, 2026-11-07). */
export function pillSays(
  state: Pick<CardState, "tone"> | null,
  worth: PillWorth | null,
): { worth: PillWorth | null } {
  return { worth: state && state.tone !== "success" ? null : worth };
}

/** The card's state in the pill, and after a dot what `pillSays` lets it say of its money. */
export function CardStatePill({
  state,
  worth: offered,
}: {
  state: Pick<CardState, "tone" | "word">;
  worth?: PillWorth | null;
}) {
  const { worth } = pillSays(state, offered ?? null);
  const look = STATE_LOOK[state.tone];
  return (
    <span
      data-card-state={state.tone}
      data-tone={state.tone}
      className={cn(
        "inline-flex flex-none items-center gap-1 rounded-[6px] px-2 py-0.5 text-faint font-medium whitespace-nowrap",
        look.className,
      )}
    >
      <Icon name={look.icon} size="xs" />
      <span>{state.word}</span>
      {worth && (
        <>
          {" · "}
          {worth.amount && (
            <>
              <span>{worth.amount}</span>{" "}
            </>
          )}
          <span>{worth.word}</span>
        </>
      )}
    </span>
  );
}

/**
 * Why a card failed or paused, one grey line under its heading, never red: its pill already says it
 * failed. What runs past a line goes under one Details. */
export function CardWhy({ state }: { state: CardState | null }) {
  if (!state?.why) return null;
  const [line, rest] = firstSentence(state.why);
  const [reason, more] = state.reason ? firstSentence(state.reason) : [null, null];
  // With a reason, the pill has said that it didn't go: what became of it is under Details.
  const details = [reason ? line : null, rest, more].filter(Boolean).join("\n\n");
  return (
    <>
      {!reason && (
        <p className="m-0 text-meta leading-[18px] text-ink-3 [overflow-wrap:anywhere]">{line}</p>
      )}
      {reason && (
        <p className="m-0 text-meta leading-[18px] text-ink-2 [overflow-wrap:anywhere]">{reason}</p>
      )}
      {details && (
        <CardFolded>
          <p className="m-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{details}</p>
        </CardFolded>
      )}
    </>
  );
}

const ONE_LINE = 120;

function firstSentence(why: string): [string, string | null] {
  const text = why.trim();
  if (text.length <= ONE_LINE && !text.includes("\n")) return [text, null];
  const end = /\n|(?<=[.!?])\s+(?=[A-Z"“‘(])/.exec(text);
  if (!end) return [text, null];
  return [text.slice(0, end.index), text.slice(end.index + end[0].length).trim() || null];
}
