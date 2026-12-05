// The Close key on what Make opens in its place: back on the gallery with focus on the tile that
// opened it.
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
