// What a view shared for Atlas's next message (FIX-SPEC-R6 S33, decision D2): one chip on the box,
// drawn like the Canvas's picked part, the mark, `From <server>'s view`, then its first 40
// characters; removable, replaced by the next, sent with the next message and then cleared.
// Views ask 32, not yet on the list (`view_context` on `prompt.submit`). Until the contract has it the keeper
// answers the view's `ui/update-model-context` as unsupported and nothing draws this chip.
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { fromViewChip } from "./view-words";

/** What a view shared, held for the next message. */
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
