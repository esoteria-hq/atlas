// What a view shared for Atlas's next message: one removable chip on the box.
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { fromViewChip } from "./view-words";

export interface SharedFromView {
  server: string;
  text: string;
}

export function ViewChip({ shared, onRemove }: { shared: SharedFromView; onRemove: () => void }) {
  return (
    <div className="flex items-center gap-2 px-3.5 pt-2.5 text-meta text-ink-2">
      <Icon name="plug" size="xs" className="size-3.5 text-ink-3" />
      <span className="min-w-0 flex-1 truncate">
        {fromViewChip(shared.server)} · {shared.text.slice(0, 40)}
      </span>
      <Button
        variant="plain"
        size="icon-sm"
        aria-label="Don't send it"
        title="Don't send it"
        onClick={onRemove}
        type="button"
      >
        <Icon name="x" size="s" />
      </Button>
    </div>
  );
}
