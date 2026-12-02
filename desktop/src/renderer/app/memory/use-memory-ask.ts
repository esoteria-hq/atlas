// What a Memory page asks about (old Atlas apps/desktop/src/renderer/views/atlas/MemoryScreen.tsx
// `memoryAsk` on the file details): every section and how many lines it holds, what
// Atlas learned this week, and the suggested questions those make sense of; and where a question
// typed in a box that keeps lines goes: the page's asks where Atlas answers them, else a chat.
import { type MemoryFiles, useMemoryFiles } from "../../api/memory";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { memoryAsk } from "../page-ask/page-asks";
import { startSession, useChatStores } from "../session";
import { type MemorySection, SECTIONS, thisWeek } from "./memory-words";

/** How many lines each section holds; null while it is read, or when it couldn't be. */
export function countsOf(files: MemoryFiles | undefined): Record<MemorySection, number | null> {
  return {
    you: files?.about?.lines.length ?? null,
    context: files?.context?.length ?? null,
    business: files?.business?.lines.length ?? null,
    sell: files?.selling ? files.selling.filter((f) => f.value.trim()).length : null,
    preferences: files?.preferences?.length ?? null,
    voice: files?.voice?.lines.length ?? null,
    learned: files?.learned?.lines.length ?? null,
    archived: files?.archived?.length ?? null,
  };
}

/** The memory files, read, with each section's count, this week's lines and the page's ask. */
export function useMemoryAsk(section: MemorySection) {
  const read = useMemoryFiles();
  const now = new Date(useNow(60_000));
  const counts = countsOf(read.data);
  const week = thisWeek(read.data, now);
  const spec = memoryAsk({
    section: SECTIONS.find((s) => s.key === section)?.name ?? "Memory",
    counts: SECTIONS.map((s) => [s.name, counts[s.key]] as const),
    week: week.slice(0, 12).map((line) => line.text),
  });
  return { read, now, counts, week, spec };
}

/** Asks a question typed where a line is kept: about Memory on the page while Atlas answers the
 * page's asks, else in a chat of its own, which opens. True once it is on its way; false keeps
 * the words in the box (Atlas can't be reached). */
export function useMemoryQuestion(asking: { available: boolean; ask: (question: string) => void }) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  return (question: string): boolean => {
    if (!asking.available) return startSession(chat, navigator, question);
    asking.ask(question);
    return true;
  };
}
