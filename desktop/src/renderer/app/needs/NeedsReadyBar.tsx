// Floating bottom approval bar on Needs you: shows the live card's Grow/Save impact, primary
// shortcut, and live 5s Undo countdown while sending.
import { useStore } from "@nanostores/react";
import { type Need, needWorth } from "../../api/needs";
import { figure } from "../../api/worth";
import { BOOK } from "../../components/book-mark";
import { Orb } from "../../components/orb/Orb";
import { onPcKeyboard } from "../../lib/platform";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { $heard, undoFor, undoHeard } from "../../store/voice";

export function NeedsReadyBar({ need }: { need: Need | undefined }) {
  const heardMap = useStore($heard);
  const now = useNow(500);
  if (!need || need.from !== "approval" || need.kind !== "yes" || need.heldBy || need.leaving)
    return null;
  if (need.group) return null;

  const card = need.part.card;
  if (card.status !== "pending") return null;

  const heard = heardMap[card.id];
  const waitMs = heard ? undoFor(heard) : 0;
  const counting = !!heard && waitMs > 0;
  const left = counting ? Math.max(0, Math.ceil((heard.at + waitMs - now) / 1000)) : null;

  const worth = needWorth(need);
  const yesLabel = card.yes_word || "Send";
  const keyHint = onPcKeyboard() ? "Ctrl+Enter" : "⌘ return";

  const triggerMainKey = () => {
    const button = document.querySelector<HTMLButtonElement>(
      `[data-card="${CSS.escape(card.id)}"] [data-main-key]:not(:disabled)`,
    );
    button?.click();
  };

  return (
    <div
      role="region"
      aria-label="Ready for your yes"
      data-needs-ready-bar=""
      className="pointer-events-none sticky bottom-4 z-10 mt-2 flex justify-center"
    >
      <div className="pointer-events-auto inline-flex max-w-full items-center gap-3 rounded-full bg-ink px-3.5 py-2 text-meta text-paper-2 shadow-pop">
        <Orb size={18} state={counting ? "working" : "idle"} />
        {counting && left !== null ? (
          <>
            <span role="status" className="font-medium whitespace-nowrap tabular-nums">
              Sending in {left} s
            </span>
            <button
              type="button"
              data-raw="chip"
              onClick={() => undoHeard(card.id)}
              className="inline-flex h-6 items-center rounded-full bg-paper-2 px-2.5 text-faint font-medium text-ink transition-opacity hover:opacity-90"
            >
              Undo
            </button>
          </>
        ) : (
          <>
            <span className="truncate font-medium">Ready for your yes</span>
            {worth && (
              <span className="inline-flex flex-none items-center gap-1.5 rounded-full bg-white/10 px-2 py-0.5 text-faint tabular-nums">
                <span
                  aria-hidden="true"
                  className={cn("inline-block size-1.5 rounded-full", BOOK[worth.book].dot)}
                />
                <span className="font-medium">{figure(worth)}</span>
                <span className="opacity-80">{BOOK[worth.book].word}</span>
              </span>
            )}
            <button
              type="button"
              data-raw="chip"
              disabled={need.part.deciding || !!card.review_problem}
              onClick={triggerMainKey}
              className="inline-flex h-6 flex-none items-center gap-1.5 rounded-full bg-paper-2 px-2.5 text-faint font-medium text-ink transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              <span>{yesLabel}</span>
              <kbd className="font-mono text-[10px] opacity-70">{keyHint}</kbd>
            </button>
          </>
        )}
      </div>
    </div>
  );
}
