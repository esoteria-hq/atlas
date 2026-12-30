// What a field opens under itself (a month, a list of times), in the menus' look.
import { Popover as Primitive } from "radix-ui";
import type { ComponentProps } from "react";
import { cn } from "@renderer/lib/utils";

export const Popover = Primitive.Root;
export const PopoverTrigger = Primitive.Trigger;
export const PopoverAnchor = Primitive.Anchor;

export function PopoverContent({ className, ...props }: ComponentProps<typeof Primitive.Content>) {
  return (
    <Primitive.Portal>
      <Primitive.Content
        // Under its field, not in the middle of the page as a window is (verify-atlas's look).
        data-look-anchored=""
        align="start"
        sideOffset={4}
        collisionPadding={8}
        // A window holds the page still by taking the wheel; this list floats over it and scrolls.
        onWheel={(event) => event.stopPropagation()}
        onTouchMove={(event) => event.stopPropagation()}
        className={cn(
          // Over a window (z-70), which its field may sit in, and under a toast (z-80).
          "menu-in z-75 origin-(--radix-popover-content-transform-origin) rounded-[16px] bg-paper-2 text-ink shadow-pop outline-none",
          className,
        )}
        {...props}
      />
    </Primitive.Portal>
  );
}
