// A card's More key: every choice past the foot's three keys, in a menu.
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

export function CardMore({
  items,
  align = "end",
}: {
  items: readonly MoreItem[];
  align?: "start" | "end";
}) {
  if (!items.length) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="icon-sm" variant="ghost" aria-label="More">
          <Icon name="more" size="s" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent aria-label="More" align={align}>
        {items.map((item) => (
          <DropdownMenuItem
            key={item.label}
            {...(item.disabled !== undefined ? { disabled: item.disabled } : {})}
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
