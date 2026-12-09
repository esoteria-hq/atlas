// A decided approval card's state, the one every place shows:
// in the pill at the right of its
// top line while it goes, once it failed and on Needs you's receipt lines, and in a chat once
// settled, its settled line's pill and detail (`settledOutcome`). No card shows a status box. The
// words are the engine's (`card-outcome.ts`); only a rate limit's countdown is this app's.
import type { ApprovalCard } from "../../../contract/generated";
import type { CardState, SettledLine } from "../../components/card-frame";
import { useNow } from "../../lib/use-now";
import { LOOK, outcomeOf } from "./card-outcome";

/** Null while it waits on the user; a send waiting out a rate limit counts down to its next try. */
export function useCardState(card: ApprovalCard): CardState | null {
  const now = useNow(outcomeOf(card).reason?.kind === "rate_limited" ? 1000 : 60_000);
  return cardState(card, now);
}

/** What a decided card's pill says; `now` in milliseconds, for a rate limit's countdown. */
export function cardState(card: ApprovalCard, now: number): CardState | null {
  const outcome = outcomeOf(card);
  const look = LOOK[outcome.state];
  if (!look) return null;
  const { reason, why } = outcome;
  if (reason?.kind === "rate_limited") {
    const seconds = Math.round(reason.retry_at - now / 1000);
    return {
      tone: "working",
      word: seconds > 0 ? `Retrying in ${seconds} s` : "Retrying now",
      why,
    };
  }
  if (outcome.word === null) return null;
  const failedWith = outcome.state === "failed" && card.problem !== why ? card.problem : null;
  return { tone: look.pill, word: outcome.word, why, reason: failedWith };
}

/** "Open in Gmail" (or wherever its link goes), once it went there; nothing otherwise. */
export function OpenIn({ card }: { card: ApprovalCard }) {
  const app = card.link_app || (card.body.kind === "slack.send" ? "Slack" : null);
  if (card.status !== "sent" || !app || !card.link?.startsWith("https://")) return null;
  return (
    <a
      href={card.link}
      target="_blank"
      rel="noreferrer"
      className="w-fit text-ink underline underline-offset-[3px]"
    >
      Open in {app}
    </a>
  );
}

/** What a settled card in a chat shrinks to: its pill and detail; null
 * while it waits or goes (a paid quote's work too), while Atlas checks on it or can't tell whether
 * it went, and while it is stuck with Try again, all of which stay whole. */
export function settledOutcome(card: ApprovalCard): Omit<SettledLine, "icon" | "source"> | null {
  const outcome = outcomeOf(card);
  const tone = LOOK[outcome.state]?.settled;
  if (!tone || outcome.word === null || (outcome.state === "failed" && card.stuck)) return null;
  return { outcome: outcome.word, tone, detail: outcome.detail ?? undefined };
}
