// Canvas selection chip shown above a composer when the user pointed at part of a Canvas.
import type { CanvasSelection } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";

export function PickedChip({
  picked,
  onRemove,
}: {
  picked: CanvasSelection;
  onRemove?: (() => void) | undefined;
}) {
  const said = picked.text ? ` · ${picked.text}` : "";
  return (
    <div className="flex items-center gap-2 px-3.5 pt-2.5 text-meta text-ink-2">
      <span className="min-w-0 flex-1 truncate">
        About this part of the Canvas: {picked.block}
        {said}
      </span>
      {onRemove && (
        <Button
          variant="plain"
          size="icon-sm"
          aria-label="Don't point at it"
          title="Don't point at it"
          onClick={onRemove}
          type="button"
        >
          <Icon name="x" size="s" />
        </Button>
      )}
    </div>
  );
}
