// A view shown as one row of the chat (FIX-SPEC-R6 S28, S29): a live view past the three the chat
// mounts, an older view of its kind (past), or the view that is open beside the chat (raised,
// current). Flat, 44 px, a button: Return or a click opens it beside. A past view's age needs
// the card's time (views ask 34; needs Vivek: V45), so none is printed yet.
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import { viewLabel } from "./view-words";

export function ViewRow({
  server,
  past,
  current,
  onOpen,
}: {
  server: string;
  past: boolean;
  /** This view is open beside the chat. */
  current: boolean;
  onOpen: () => void;
}) {
  return (
    <button
      type="button"
      data-raw="row"
      data-view-row=""
      aria-current={current ? "true" : undefined}
      aria-label={viewLabel(server)}
      onClick={onOpen}
      className={cn(
        "flex h-11 w-full items-center gap-2 rounded-[10px] px-3 text-left text-body text-ink-2 hover:bg-paper-3 focus-visible:bg-paper-2 focus-visible:shadow-(--shadow-raise)",
        current && "raise",
      )}
    >
      <Icon name="plug" size="xs" className="size-3.5 text-ink-3" />
      <span className="min-w-0 flex-1 truncate">{server}</span>
      {past && <span className="sr-only">Older</span>}
    </button>
  );
}
