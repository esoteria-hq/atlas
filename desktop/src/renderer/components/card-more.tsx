// A card's More key (REDESIGN-R5 P6, FIX-SPEC-R5 R4): a card's foot shows at most three keys (put it
// off, refuse it, do it); every other choice sits behind this one key, first in the foot, opening a
// menu of plain rows in the order given. Built on the menu a draft's Needs approval uses
// (components/ui/dropdown-menu, Radix): Escape closes it and focus returns to the key.
import { Icon } from "./icon";
import { Button } from "./ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";

/** One choice behind More: its words and what pressing it does, as its own key did. */
export interface MoreItem {
  label: string;
  run: () => void;
  disabled?: boolean;
}

export function CardMore({ items }: { items: readonly MoreItem[] }) {
  if (!items.length) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="sm" variant="ghost" aria-label="More">
          <Icon name="more" size="s" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent aria-label="More" align="end">
        {items.map((item) => (
          <DropdownMenuItem
            key={item.label}
            disabled={item.disabled}
            onSelect={item.run}
            className="h-[30px]"
          >
            {item.label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
