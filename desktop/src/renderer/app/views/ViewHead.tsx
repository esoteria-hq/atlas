// A view's one head line, inside the card above the frame: the connection's mark and its name.
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { OPEN_BESIDE } from "./view-words";

export function ViewHead({
  server,
  fromHelper = false,
  onOpenBeside,
}: {
  server: string;
  raised?: boolean;
  fromHelper?: boolean;
  onOpenBeside?: () => void;
}) {
  return (
    <header className="flex h-9 flex-none items-center gap-2 border-b border-hair-2 px-3 text-meta text-ink-2 forced-colors:border-[CanvasText]">
      <Icon name="plug" size="xs" className="size-3.5 text-ink-3" />
      <span className="min-w-0 flex-1 truncate font-medium text-ink">{server}</span>
      {fromHelper && <Chip className="flex-none">From helper</Chip>}
      {onOpenBeside && (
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
