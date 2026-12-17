// Brand v6.6 monochrome :emoji: autocomplete listbox shown above the chat composer.
import { cn } from "../../lib/utils";
import type { EmojiEntry } from "./composer-craft";

export function EmojiMenu({
  items,
  activeIndex,
  onHoverIndex,
  onSelect,
}: {
  items: readonly EmojiEntry[];
  activeIndex: number;
  onHoverIndex: (index: number) => void;
  onSelect: (entry: EmojiEntry) => void;
}) {
  if (items.length === 0) return null;
  return (
    <div
      role="listbox"
      aria-label="Emoji suggestions"
      className="flex flex-wrap gap-1 rounded-[14px] border border-hair-2 bg-paper-2 p-1.5 shadow-pop select-none"
    >
      {items.map((item, index) => {
        const active = index === activeIndex;
        return (
          <button
            key={item.shortcode}
            type="button"
            role="option"
            aria-selected={active}
            onMouseDown={(event) => {
              event.preventDefault();
              onSelect(item);
            }}
            onPointerEnter={() => onHoverIndex(index)}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-[10px] px-2 py-1 text-meta text-ink-2 transition-colors",
              active ? "bg-paper-3 text-ink" : "hover:bg-paper-3 hover:text-ink",
            )}
          >
            <span aria-hidden="true">{item.emoji}</span>
            <span className="font-mono text-faint">:{item.shortcode}:</span>
          </button>
        );
      })}
    </div>
  );
}
