// shadcn/ui's DropdownMenu (new-york-v4, on Radix) in old Atlas's menu look; the rail's menus take
// their own.
import { DropdownMenu as Primitive } from "radix-ui";
import { createContext, use } from "react";
import type * as React from "react";
import { cn } from "@renderer/lib/utils";
import { Icon, type IconName } from "@renderer/components/icon";

const DropdownMenu = Primitive.Root;
const DropdownMenuTrigger = Primitive.Trigger;

type MenuLook = "plain" | "rail";

const LOOKS: Record<MenuLook, { panel: string; row: string }> = {
  plain: { panel: "bg-paper-2 p-1.5", row: "h-[34px] rounded-[10px] text-meta text-ink" },
  rail: {
    panel: "bg-paper-2 p-1.5",
    row: "h-9 rounded-[10px] text-body text-ink-2 data-[highlighted]:text-ink aria-[current=page]:bg-paper-3 aria-[current=page]:font-medium aria-[current=page]:text-ink",
  },
};

const Look = createContext<MenuLook>("plain");

function DropdownMenuContent({
  className,
  sideOffset = 4,
  align = "end",
  look = "plain",
  ...props
}: React.ComponentProps<typeof Primitive.Content> & { look?: MenuLook }) {
  return (
    <Primitive.Portal>
      <Look value={look}>
        <Primitive.Content
          sideOffset={sideOffset}
          align={align}
          data-look={look}
          className={cn(
            // Over a window (z-70), which may hold its key, and under a toast (z-80).
            "menu-in z-75 flex min-w-[184px] origin-(--radix-dropdown-menu-content-transform-origin) flex-col rounded-[16px] shadow-pop",
            LOOKS[look].panel,
            className,
          )}
          {...props}
        />
      </Look>
    </Primitive.Portal>
  );
}

/** A row: plain, `deny` in warning red for a destructive one, or `quiet`, small and grey, for a
 * line that says where the menu is before what it does (the account line over the rail's account
 * menu). */
function DropdownMenuItem({
  className,
  variant = "plain",
  mark,
  children,
  ...props
}: React.ComponentProps<typeof Primitive.Item> & {
  variant?: "plain" | "deny" | "quiet";
  mark?: IconName;
}) {
  const look = use(Look);
  return (
    <Primitive.Item
      className={cn(
        "flex cursor-default items-center gap-2.5 px-2.5 outline-none select-none data-[highlighted]:bg-paper-3 data-[disabled]:text-ink-3",
        LOOKS[look].row,
        variant === "deny" &&
          "text-warn data-[highlighted]:bg-warn-soft data-[highlighted]:text-warn",
        variant === "quiet" && "h-8 text-faint text-ink-3",
        className,
      )}
      {...props}
    >
      {mark && <Icon name={mark} size="s" />}
      {children}
    </Primitive.Item>
  );
}

function DropdownMenuSeparator({
  className,
  ...props
}: React.ComponentProps<typeof Primitive.Separator>) {
  return <Primitive.Separator className={cn("mx-1 my-1 h-px bg-hair-2", className)} {...props} />;
}

const DropdownMenuRadioGroup = Primitive.RadioGroup;

function DropdownMenuRadioItem({
  className,
  children,
  mark,
  ...props
}: React.ComponentProps<typeof Primitive.RadioItem> & { mark?: IconName }) {
  return (
    <Primitive.RadioItem
      className={cn(
        "flex h-[34px] cursor-default items-center justify-between gap-2.5 rounded-[10px] px-2.5 text-meta text-ink outline-none select-none data-[highlighted]:bg-paper-3 data-[disabled]:text-ink-3",
        className,
      )}
      {...props}
    >
      {mark ? (
        <span className="flex min-w-0 flex-1 items-center gap-2.5">
          <Icon name={mark} size="s" />
          {children}
        </span>
      ) : (
        children
      )}
      <Primitive.ItemIndicator>
        <Icon name="check" size="s" />
      </Primitive.ItemIndicator>
    </Primitive.RadioItem>
  );
}

export {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
};
