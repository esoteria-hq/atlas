// A view shown as one row of the chat, a button that opens it beside.
import { Icon } from "../../components/icon";
import { Chip } from "../../components/ui/chip";
import { cn } from "../../lib/utils";
import { viewLabel } from "./view-words";

export function ViewRow({
  server,
  past,
  current,
  fromHelper = false,
  onOpen,
}: {
  server: string;
  past: boolean;
  current: boolean;
  fromHelper?: boolean;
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
      {fromHelper && <Chip className="flex-none">From helper</Chip>}
      {past && <span className="sr-only">Older</span>}
    </button>
  );
}
