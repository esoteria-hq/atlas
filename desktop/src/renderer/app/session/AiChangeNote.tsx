// The line across a reply where another AI took over from the last to answer in the chat, and why.
import { aiChangeWords } from "../../lib/ai-change-words";
import { useNow } from "../../lib/use-now";
import type { AiChange } from "../../store/chat-transcript";

export function AiChangeNote({ change }: { change: AiChange }) {
  const now = useNow(60_000);
  return (
    <div data-ai-change="" className="flex items-center gap-3 py-1">
      <span aria-hidden="true" className="h-px flex-1 bg-hair" />
      <p className="m-0 min-w-0 text-center text-faint text-ink-3">{aiChangeWords(change, now)}</p>
      <span aria-hidden="true" className="h-px flex-1 bg-hair" />
    </div>
  );
}
