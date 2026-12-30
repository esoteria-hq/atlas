// What a Memory page asks about, and where a question typed in a box that keeps lines goes.
import { type MemoryFiles, useMemoryFiles } from "../../api/memory";
import { useRepZone } from "../../api/settings";
import { useMinute } from "../../lib/use-now";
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

export function useMemoryAsk(section: MemorySection) {
  const read = useMemoryFiles();
  const now = useMinute();
  const zone = useRepZone();
  const counts = countsOf(read.data);
  const week = thisWeek(read.data, now, zone);
  const spec = memoryAsk({
    section: SECTIONS.find((s) => s.key === section)?.name ?? "Memory",
    counts: SECTIONS.map((s) => [s.name, counts[s.key]] as const),
    week: week.slice(0, 12).map((line) => line.text),
  });
  return { read, now, counts, week, spec };
}

/** Asks a question typed where a line is kept, on the page or else in a chat of its own; true
 * once it is on its way, false keeps the words in the box. */
export function useMemoryQuestion(asking: { available: boolean; ask: (question: string) => void }) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  return (question: string): boolean => {
    if (!asking.available) return startSession(chat, navigator, question);
    asking.ask(question);
    return true;
  };
}
