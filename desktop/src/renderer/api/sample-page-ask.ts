// A sample answer about a page for development (see sample.ts): Atlas takes a moment, then quotes
// what the page says, so the page asks can be clicked through before the engine answers about a page.
// A page's kept conversation lasts until the window reloads.
import type { AnsweredAsk, PageAnswer, PageRef } from "./page-ask";
import { sleep } from "../lib/timers";

const THINKING_MS = 900;
const kept = new Map<string, AnsweredAsk[]>();

export const sampleKeptConversation = async (conversation: string) => kept.get(conversation) ?? [];

export async function sampleAskAboutPage(
  page: PageRef,
  question: string,
  before: readonly AnsweredAsk[],
): Promise<PageAnswer> {
  await sleep(THINKING_MS);
  const said = page.lines.slice(1, 3).join(" ");
  const again = before.length > 0 ? "Following on from before: " : "";
  const answer: PageAnswer = {
    text: said
      ? `${again}**${page.title}** says: ${said}`
      : `${again}There's nothing on this page about "${question}" yet.`,
    looked: /\b(meeting|today|week|call)\b/i.test(question) ? ["calendar"] : [],
  };
  if (page.conversation) {
    kept.set(page.conversation, [
      ...(kept.get(page.conversation) ?? []),
      { question, answer: answer.text },
    ]);
  }
  return answer;
}
