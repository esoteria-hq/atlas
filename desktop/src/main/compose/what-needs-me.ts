// "What needs me?" said to Compose: the words that ask it, and what the capsule answers.
import type { NeedsSummary } from "../../shared/needs-summary";

/** Words that ask what needs the user, as said ("What needs me?", "what's waiting for me"). */
export const WHAT_NEEDS_ME = new Set([
  "what needs me",
  "what needs my attention",
  "what needs my yes",
  "what needs you",
  "whats waiting for me",
  "what is waiting for me",
  "what do you need from me",
  "anything for me",
  "show me what needs me",
  "needs you",
]);

export function asksWhatNeedsMe(words: string): boolean {
  const said = words
    .toLowerCase()
    .replace(/['‘’]/g, "")
    .split(/[^\p{L}\p{N}]+/u)
    .filter((word) => word && word !== "please" && word !== "atlas")
    .join(" ");
  return WHAT_NEEDS_ME.has(said);
}

/** The answer's line: how many things need the user, and how many of them now. */
export function needsHead(summary: Pick<NeedsSummary, "count" | "now">): string {
  return summary.count
    ? `${summary.count === 1 ? "One thing needs" : `${summary.count} things need`} you${summary.now ? `, ${summary.now === summary.count ? "now" : `${summary.now} now`}` : ""}.`
    : "Nothing needs you right now.";
}

/** The answer's words when no card shows: the first thing waiting, or where things come. */
export function needsText(first: NeedsSummary["items"][number] | undefined): string {
  return first
    ? `First: ${/[.?!]$/.test(first.title) ? first.title : `${first.title}.`} It's waiting in Needs you.`
    : "Atlas brings things to Needs you when they need you.";
}
