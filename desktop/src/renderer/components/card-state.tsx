// A card's state once the user has done their part: the pill at the right of its top line and the
// one line of why under its heading (GLOSSARY: Card state).
import { cn } from "../lib/utils";
import { CardDetails } from "./card-details";
import { Icon, type IconName } from "./icon";

/** How a card stands once the user has done their part, as the pill at the right of its top line
 * says it: grey with a clock while Atlas works on it, ink with a tick once done, the warning colour
 * with an alert once it failed, ink with the pause mark once paused or stopped, grey once it closed
 * without going (denied, dismissed, expired), grey with the hand of the Screen's Hand back once the
 * user handed back a card they took to send themselves, which claims neither that it went nor that
 * it didn't. */
export type CardStateTone = "working" | "success" | "failure" | "stopped" | "quiet" | "handed";

/** A card's state: its pill's tone and word ("Sending…", "Sent", "Didn't send", "Dismissed"),
 * why, in the engine's words, for the one line under its heading, and once it failed, the reason
 * it came back with when that line is the engine's own sentence instead ("Your Mac isn't
 * reachable right now…" under "This text didn't go, and nothing was sent."). */
export interface CardState {
  tone: CardStateTone;
  word: string;
  why?: string | null;
  reason?: string | null;
}

/** How a settled card's outcome reads: done, failed, or closed without going. */
export type SettledTone = Exclude<CardStateTone, "working">;

/** Each state's icon and colours: every state says its word beside its icon, never colour alone. */
export const STATE_LOOK: Record<CardStateTone, { icon: IconName; className: string }> = {
  working: { icon: "clock", className: "bg-paper text-answer" },
  success: { icon: "check", className: "bg-done-soft text-done" },
  failure: { icon: "alert", className: "bg-warn-soft text-warn" },
  // Paused or stopped: a state, not a failure, so ink with the pause mark (Fable 2026-11-13).
  stopped: { icon: "pause", className: "bg-paper text-ink" },
  quiet: { icon: "x", className: "bg-paper text-answer" },
  handed: { icon: "hand", className: "bg-paper text-answer" },
};

/** A card's money as its pill says it: its figure and book ("$14,000", "Grow"), or Answer alone. */
export interface PillWorth {
  amount?: string;
  word: string;
}

/** What a card's pill says, decided here for every card, its row on Needs you and Home, and the
 * card opened (GLOSSARY: Card state, Card category): the one thing the user needs now. A card Atlas
 * works on, or that stopped, failed, paused or closed, says its state alone (live 2026-11-07
 * "Paused · Answer" read as "you must answer"); one that went says its state and its money ("Sent ·
 * $14,000 Grow", "Sent · Answer"); one waiting says its tag, Grow or Save beside a figure, else
 * Answer (the user kept Answer, 2026-11-07). */
export function pillSays(
  state: Pick<CardState, "tone"> | null,
  worth: PillWorth | null,
): { worth: PillWorth | null } {
  return { worth: state && state.tone !== "success" ? null : worth };
}

/** The card's state in the pill at the right of its top line (or on its settled line), and after
 * a dot what `pillSays` lets it say of its money ("Sent · $14,000 Grow"). While a card waits its
 * tag (`app/approvals/CategoryTag.tsx`) stands there instead. */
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
        "inline-flex flex-none items-center gap-1 rounded-full px-2 py-0.5 text-faint font-medium whitespace-nowrap tabular-nums",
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

/** Why a card failed or paused (or what Atlas waits out while it works, or what a provider said of
 * a send it took), one grey line under its heading: its pill already says it failed, so the reason
 * is never red (the user, 2026-11-06). A failed card's reason, when the line is the engine's own
 * sentence, is a line under it in the second ink, the words the user acts on. Each shows its first
 * sentence when too long for a line, and what follows of either goes under one Details. */
export function CardWhy({ state }: { state: CardState | null }) {
  if (!state?.why) return null;
  const [line, rest] = firstSentence(state.why);
  const [reason, more] = state.reason ? firstSentence(state.reason) : [null, null];
  const details = [rest, more].filter(Boolean).join("\n\n");
  return (
    <>
      <p className="m-0 text-meta leading-[18px] text-ink-3 [overflow-wrap:anywhere]">{line}</p>
      {reason && (
        <p className="m-0 text-meta leading-[18px] text-ink-2 [overflow-wrap:anywhere]">{reason}</p>
      )}
      {details && (
        <CardDetails>
          <p className="m-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{details}</p>
        </CardDetails>
      )}
    </>
  );
}

/** About as many characters as the reason's one line holds on a card. */
const ONE_LINE = 120;

/** A reason as one line and what follows it: whole when it fits, else its first sentence (or line)
 * and the rest. */
function firstSentence(why: string): [string, string | null] {
  const text = why.trim();
  if (text.length <= ONE_LINE && !text.includes("\n")) return [text, null];
  const end = /\n|(?<=[.!?])\s+(?=[A-Z"“‘(])/.exec(text);
  if (!end) return [text, null];
  return [text.slice(0, end.index), text.slice(end.index + end[0].length).trim() || null];
}
