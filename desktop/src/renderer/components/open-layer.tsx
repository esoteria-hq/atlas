// One open thing on a page, on Radix's dismissable layer, so one Escape closes only the topmost
// thing open.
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

/** The open thing as one layer: `onClose` runs on its Escape and puts focus back on what opened it.
 * The child is the open thing's own element (no box is added). */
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

export function closeFold(onClose: () => void, back: { current: HTMLElement | null }): void {
  onClose();
  back.current?.focus();
}

/** An open fold inside an open thing is a layer of its own: one Escape folds it and leaves focus on
 * its key; the next closes the thing it sits in. */
export function FoldLayer({
  onClose,
  back,
}: {
  onClose: () => void;
  back: { current: HTMLElement | null };
}) {
  return (
    <OpenLayer onClose={() => closeFold(onClose, back)}>
      <span hidden />
    </OpenLayer>
  );
}
