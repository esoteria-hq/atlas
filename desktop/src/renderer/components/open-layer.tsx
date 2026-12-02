// One open thing on a page (RULINGS-R5-VERDICT Rule B): an opened card, Finding or Result, a
// receipt, a file panel, a routine's sheet. Each sits on Radix's dismissable layer, the same stack
// its dialogs, menus and the ⌘K palette join, so one Escape closes only the topmost thing open,
// wherever focus is: in it, on a row beside it, or in the rail. A menu or dialog opened over it is
// higher in the stack and takes its Escape first. A text field being edited keeps the press: the
// window's own Escape takes it out of the field first (app/shell/Shell.tsx), and the next press
// closes. A click elsewhere closes nothing. With nothing open, Escape follows the page's crumb or
// does nothing (Shell.tsx); it never walks history.
import { DismissableLayer } from "@radix-ui/react-dismissable-layer";
import type { ReactNode } from "react";

/** Whether Escape on `target` belongs to the field it is in (leaving it), not to the layer. */
export function inField(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement ||
    (target instanceof HTMLElement && target.isContentEditable)
  );
}

/** The open thing as one layer: `onClose` runs on its Escape and puts focus back on the row or key
 * that opened it (Rule C.5). The child is the open thing's own element (no box is added). */
export function OpenLayer({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  return (
    <DismissableLayer
      asChild
      onEscapeKeyDown={(event) => {
        if (event.isComposing || event.repeat || inField(event.target)) return;
        event.preventDefault();
        onClose();
      }}
    >
      {children}
    </DismissableLayer>
  );
}

/** An open fold inside an open thing (`How?` in a receipt, `Details` on a card) is a layer of its
 * own (D-c2, R138): one Escape folds it and leaves focus on its key; the next closes the thing it
 * sits in. Drawn while the fold is open, beside its key. */
export function FoldLayer({
  onClose,
  back,
}: {
  onClose: () => void;
  back: { current: HTMLElement | null };
}) {
  return (
    <OpenLayer
      onClose={() => {
        onClose();
        back.current?.focus();
      }}
    >
      <span hidden />
    </OpenLayer>
  );
}
