// A double click that closes a window lands its second press on whatever stood behind it. That
// press was meant for the window, so it presses nothing.
import { useEffect } from "react";

const FLOATS = '[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"]';
/** How soon and how near a press is the second of a pair. */
const PAIR_MS = 500;
const PAIR_PX = 8;

const isGone = (float: Element) =>
  !float.isConnected || float.getAttribute("data-state") === "closed";

/** One listener for the window. `detail` is the browser's own count of presses in one place; a
 * pointer going down has none, so that goes by the time and the place. */
export function useSecondPress(): void {
  useEffect(() => {
    let first: { float: Element | null; at: number; x: number; y: number } | null = null;
    const isSecond = (event: MouseEvent) =>
      event.type === "pointerdown"
        ? event.isTrusted &&
          !!first &&
          event.timeStamp - first.at < PAIR_MS &&
          Math.hypot(event.clientX - first.x, event.clientY - first.y) < PAIR_PX
        : event.detail > 1;
    const pressed = (event: MouseEvent) => {
      if (isSecond(event)) {
        if (!first?.float || !isGone(first.float)) return;
        event.preventDefault();
        event.stopPropagation();
      } else if (event.type === "click") {
        const { target, timeStamp: at, clientX: x, clientY: y } = event;
        first = { float: target instanceof Element ? target.closest(FLOATS) : null, at, x, y };
      }
    };
    const kinds = ["pointerdown", "mousedown", "click", "dblclick"] as const;
    for (const kind of kinds) window.addEventListener(kind, pressed, true);
    return () => {
      for (const kind of kinds) window.removeEventListener(kind, pressed, true);
    };
  }, []);
}
