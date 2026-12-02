// A view's one head line (FIX-SPEC-R6 S28), drawn by the window inside the card, above the frame:
// the connection's mark and its name, nothing else. No tool name, no kind word, no menu. The
// mark is the plug until the card names its connection (views ask 34; needs Vivek: V45). On
// the raised card only, the open key at the right end opens the view beside the chat (S29).
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { OPEN_BESIDE } from "./view-words";

export function ViewHead({
  server,
  raised,
  onOpenBeside,
}: {
  server: string;
  raised: boolean;
  /** Absent where there is no pane to open it in. */
  onOpenBeside?: () => void;
}) {
  return (
    <header className="flex h-8 flex-none items-center gap-2 px-3 text-meta text-ink-2 forced-colors:border-b forced-colors:border-[CanvasText]">
      <Icon name="plug" size="xs" className="size-3.5 text-ink-3" />
      <span className="min-w-0 flex-1 truncate">{server}</span>
      {raised && onOpenBeside && (
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={OPEN_BESIDE}
          title={OPEN_BESIDE}
          onClick={onOpenBeside}
        >
          <Icon name="expand" size="xs" />
        </Button>
      )}
    </header>
  );
}
