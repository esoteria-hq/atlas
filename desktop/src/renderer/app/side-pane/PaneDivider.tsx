// The line between the chat and the side pane, which the rep drags (or moves with the arrow keys)
// to give the pane more or less of the page. The width is the rep's, kept on this computer.
import { useStore } from "@nanostores/react";
import { type RefObject, useRef } from "react";
import { useSidePane } from "../../store/side-pane";

/** The narrowest the pane goes, and what it always leaves the chat. */
export const PANE_MIN = 360;
const CHAT_MIN = 360;
const KEY_STEP = 40;

export function PaneDivider({ pane }: { pane: RefObject<HTMLElement | null> }) {
  const sidePane = useSidePane();
  const stored = useStore(sidePane.$width);
  const drag = useRef<{ x: number; width: number } | null>(null);
  const clamp = (width: number) => {
    const room = pane.current?.parentElement?.clientWidth || Infinity;
    return Math.round(Math.max(PANE_MIN, Math.min(width, room - CHAT_MIN)));
  };
  const current = () => clamp(stored ?? pane.current?.getBoundingClientRect().width ?? PANE_MIN);
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the side pane"
      aria-valuemin={PANE_MIN}
      aria-valuenow={current()}
      tabIndex={0}
      className="group absolute inset-y-0 -left-1 z-20 w-2 cursor-col-resize outline-none max-[900px]:hidden"
      onPointerDown={(event) => {
        drag.current = { x: event.clientX, width: current() };
        event.currentTarget.setPointerCapture?.(event.pointerId);
      }}
      onPointerMove={(event) => {
        if (!drag.current) return;
        sidePane.setWidth(clamp(drag.current.width + drag.current.x - event.clientX));
      }}
      onPointerUp={(event) => {
        drag.current = null;
        event.currentTarget.releasePointerCapture?.(event.pointerId);
      }}
      onKeyDown={(event) => {
        const step = { ArrowLeft: KEY_STEP, ArrowRight: -KEY_STEP }[event.key];
        if (step === undefined) return;
        event.preventDefault();
        sidePane.setWidth(clamp(current() + step));
      }}
    >
      <span
        aria-hidden="true"
        className="mx-auto block h-full w-px bg-transparent group-hover:bg-grow-line group-focus-visible:bg-grow"
      />
    </div>
  );
}
