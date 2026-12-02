// The Close key on what Make opens in its place, a piece or a project's site view: the same move as
// Escape there, back on the gallery with focus on the tile that opened it (ESO-164). It is the × key
// the app's other open things wear (a file's card, a receipt).
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { MAKE_WORDS } from "./make-words";

export function CloseKey({ onClose, className }: { onClose: () => void; className?: string }) {
  return (
    <Button
      variant="plain"
      size="icon-sm"
      aria-label={MAKE_WORDS.close}
      title={MAKE_WORDS.close}
      className={cn("flex-none", className)}
      onClick={onClose}
    >
      <Icon name="x" size="s" />
    </Button>
  );
}
