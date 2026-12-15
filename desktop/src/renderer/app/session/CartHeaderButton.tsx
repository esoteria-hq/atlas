// Header pill opening the 14-day chat shopping cart drawer when items are queued.
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";

export function CartHeaderButton({
  totalCount,
  open = false,
  onClick,
}: {
  totalCount: number;
  open?: boolean | undefined;
  onClick: () => void;
}) {
  if (totalCount <= 0) return null;
  const label = `Open cart with ${totalCount} ${totalCount === 1 ? "item" : "items"}`;
  return (
    <Button
      type="button"
      size="sm"
      variant={open ? "primary" : "quiet"}
      aria-label={label}
      aria-expanded={open}
      onClick={onClick}
      className="flex-none"
    >
      <Icon name="ops" size="s" />
      <span>Cart ({totalCount})</span>
    </Button>
  );
}
