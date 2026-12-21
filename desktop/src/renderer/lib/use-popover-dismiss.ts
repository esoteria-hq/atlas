// Dismiss an open popover on Escape or a pointer press outside the panel and its trigger.
import { type RefObject, useEffect } from "react";

export function usePopoverDismiss(
  panelRef: RefObject<HTMLElement | null>,
  onClose: () => void,
  triggerSelector?: string,
): void {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
    };
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target;
      if (target instanceof Node && panelRef.current && !panelRef.current.contains(target)) {
        const trigger =
          triggerSelector && target instanceof Element ? target.closest(triggerSelector) : null;
        if (!trigger) onClose();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [panelRef, onClose, triggerSelector]);
}
