// A decided approval card's state, the one every place shows (GLOSSARY: Card layout,
// .scratch/home-today-output/issues/05-card-state-in-the-pill.md): in the pill at the right of its
// top line while it goes, once it failed and on Needs you's receipt lines, and in a chat once
// settled, its settled line's pill and detail (`settledOutcome`). No card shows a status box. The
// words are the engine's (`card-outcome.ts`); only a rate limit's countdown is this app's.
import type { ApprovalCard } from "../../../contract/generated";
import type { CardState, SettledLine } from "../../components/card-frame";
import { useNow } from "../../lib/use-now";
import { LOOK, outcomeOf } from "./card-outcome";

/** The card's state now; null while it waits on the user (its tag stands in the pill then). A
 * send waiting out its provider's rate limit counts down to its next try. */
export function useCardState(card: ApprovalCard): CardState | null {
  const now = useNow(outcomeOf(card).reason?.kind === "rate_limited" ? 1000 : 60_000);
  return cardState(card, now);
}

/** What a decided card's pill says (`now` in milliseconds, for a rate limit's countdown), and the
 * line of why under its heading (a failed one's reason under it), as the engine decided them:
 * Atlas working on it ("Sending…", "Checking…", "Retrying in 12 s"), not knowing whether it went,
 * its yes failed with nothing gone, else how it settled. */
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
  // A failed card's line is the engine's own sentence for its kind when it has one
  // (`stopped_on`); the reason it came back with is said under it, once.
  const failedWith = outcome.state === "failed" && card.problem !== why ? card.problem : null;
  return { tone: look.pill, word: outcome.word, why, reason: failedWith };
}

/** "Open in Gmail" (or wherever its link goes), once it went there; nothing otherwise. */
export function OpenIn({ card }: { card: ApprovalCard }) {
  const app = card.link_app || (card.slack ? "Slack" : null);
  if (card.status !== "sent" || !app || !card.link?.startsWith("https://")) return null;
  return (
    // Main opens it in its app or the user's browser (windows.ts), never in this window.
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

/** What a settled card in a chat shrinks to: its pill and detail (GLOSSARY: Settled line); null
 * while it waits or goes (a paid quote's work too), while Atlas checks on it or can't tell whether
 * it went, and while it is stuck with Try again, all of which stay whole. */
export function settledOutcome(card: ApprovalCard): Omit<SettledLine, "icon" | "source"> | null {
  const outcome = outcomeOf(card);
  const tone = LOOK[outcome.state]?.settled;
  if (!tone || outcome.word === null || (outcome.state === "failed" && card.stuck)) return null;
  return { outcome: outcome.word, tone, detail: outcome.detail ?? undefined };
}
