// shadcn/ui's DropdownMenu (new-york-v4, on Radix) in old Atlas's menu look (`.smenu`): a paper
// panel with a pop shadow, 32px rows, rose for a destructive row, and a tick on the chosen one of a
// group of choices, and a hairline between a menu's parts. A row may wear a mark, a 16 px glyph
// before its words, as a chip does. The rail's menus take the sidebar mockup's look instead (`look`
// on the panel): a brighter panel, 34 px rows in the body's size, the page the window is on lit.
import { DropdownMenu as Primitive } from "radix-ui";
import { createContext, use } from "react";
import type * as React from "react";
import { cn } from "@renderer/lib/utils";
import { Icon, type IconName } from "@renderer/components/icon";

const DropdownMenu = Primitive.Root;
const DropdownMenuTrigger = Primitive.Trigger;

/** A menu's look: old Atlas's everywhere, the sidebar mockup's in the rail. */
type MenuLook = "plain" | "rail";

const LOOKS: Record<MenuLook, { panel: string; row: string }> = {
  plain: { panel: "bg-paper p-1", row: "h-8 rounded-[6px] text-meta text-ink" },
  rail: {
    panel: "bg-paper-2 p-1.5",
    // The row of the page the window is on, as the rail lights its row.
    row: "h-[34px] rounded-md text-body text-ink-2 data-[highlighted]:text-ink aria-[current=page]:bg-paper-3 aria-[current=page]:font-medium aria-[current=page]:text-ink",
  },
};

/** The look of the menu a row is in, set by its panel. */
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
            "z-61 flex min-w-[176px] flex-col rounded-inset shadow-pop",
            LOOKS[look].panel,
            className,
          )}
          {...props}
        />
      </Look>
    </Primitive.Portal>
  );
}

/** A row: plain, `deny` in rose for a destructive one, or `quiet`, small and grey, for a line that
 * says where the menu is before what it does (the account line over the rail's account menu). */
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
        variant === "deny" && "text-deny",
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

/** A hairline between a menu's parts, as the rail's account menu sets its account line apart. */
function DropdownMenuSeparator({
  className,
  ...props
}: React.ComponentProps<typeof Primitive.Separator>) {
  return <Primitive.Separator className={cn("mx-1 my-1 h-px bg-hair-2", className)} {...props} />;
}

const DropdownMenuRadioGroup = Primitive.RadioGroup;

/** A choice of one among its group's, ticked at its right while it is the one. */
function DropdownMenuRadioItem({
  className,
  children,
  mark,
  ...props
}: React.ComponentProps<typeof Primitive.RadioItem> & { mark?: IconName }) {
  return (
    <Primitive.RadioItem
      className={cn(
        "flex h-8 cursor-default items-center justify-between gap-2.5 rounded-[6px] px-2.5 text-meta text-ink outline-none select-none data-[highlighted]:bg-paper-3 data-[disabled]:text-ink-3",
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
