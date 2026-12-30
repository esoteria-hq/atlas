// What a row on Activity opens to, floating beside it: a receipt, a run's result or a file. It
// stays by its row as the lane goes, and moves to the next as the arrows do.
import type { ReactNode } from "react";
import { Popover, PopoverAnchor, PopoverContent } from "../../components/ui/popover";

const FAR = { left: 0, top: 0 };

/** The row as it stands now: rows come and go under an open receipt as the page is read again. */
const placeOf = (row: string) => ({
  getBoundingClientRect: () =>
    document.getElementById(row)?.getBoundingClientRect() ?? new DOMRect(FAR.left, FAR.top, 0, 0),
  get contextElement() {
    return document.getElementById(row) ?? undefined;
  },
});

/** How wide what is beside a row stands, by the window. */
const RECEIPT_PX = 400;
const filePx = () => Math.max(380, Math.min(720, window.innerWidth - 480));
/** The space either side of it. */
const CLEAR_PX = 24;

/** Brings a row to the lane's start where neither side of it has room for what it opens to, or
 * where it isn't whole in view. */
export function makeRoom(row: string, wide = false): void {
  const node = document.getElementById(row);
  const lane = node?.closest("[data-walk-lane]")?.getBoundingClientRect();
  const box = node?.getBoundingClientRect();
  if (!node || !lane || !box) return;
  const room = (wide ? filePx() : RECEIPT_PX) + CLEAR_PX;
  const whole = box.left >= lane.left && box.right <= lane.right;
  if (whole && (lane.right - box.right >= room || box.left - lane.left >= room)) return;
  node.scrollIntoView?.({ block: "nearest", inline: "start" });
}

export function TrailBeside({
  row,
  label,
  wide = false,
  onClose,
  children,
}: {
  /** Its row's own id. */
  row: string;
  label: string;
  wide?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const at = { current: placeOf(row) };
  return (
    <Popover open onOpenChange={(open) => !open && onClose()}>
      <PopoverAnchor virtualRef={at} />
      <PopoverContent
        data-trail-beside=""
        aria-label={label}
        side="right"
        align="start"
        sideOffset={8}
        alignOffset={-12}
        collisionPadding={12}
        collisionBoundary={document.querySelector("[data-sheet]")}
        // The row keeps focus, so the arrows go on from it and what is beside it follows.
        onOpenAutoFocus={(event) => event.preventDefault()}
        onCloseAutoFocus={(event) => event.preventDefault()}
        // Only a press on the page's own ground puts it away: Back or the rail leaves it as it is,
        // so coming back finds it.
        onInteractOutside={(event) => {
          const on = event.target;
          const ground = on instanceof Element && on.closest("main") !== null;
          if (!ground || on.closest(".trail-cell, .walk-rule-row, [data-walk-lane]"))
            event.preventDefault();
        }}
        style={{ width: wide ? filePx() : RECEIPT_PX }}
        className="max-h-(--radix-popover-content-available-height) overflow-auto overscroll-contain"
      >
        {children}
      </PopoverContent>
    </Popover>
  );
}
