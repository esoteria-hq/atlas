// A sample answer about a page for development (see sample.ts); a kept conversation lasts until a
// reload.
import type { PageAnsweredAsk, PageAnswer, PageRef } from "../../src/renderer/api/page-ask";
import { sleep } from "../../src/renderer/lib/timers";

const THINKING_MS = 900;
const kept = new Map<string, PageAnsweredAsk[]>();

export const sampleKeptConversation = async (conversation: string) => kept.get(conversation) ?? [];

export async function sampleAskAboutPage(
  page: PageRef,
  question: string,
  before: readonly PageAnsweredAsk[],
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
