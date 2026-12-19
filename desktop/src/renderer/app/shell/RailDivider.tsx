// The edge between the left rail and the page sheet, which the user drags to resize the sidebar.
import { useRef, useState } from "react";
import { cn } from "../../lib/utils";
import { RAIL_MIN_WIDTH } from "../../store/rail-fold";

const KEY_STEP = 24;

export function RailDivider({
  width,
  maxWidth,
  onResize,
  onReset,
}: {
  width: number;
  maxWidth: number;
  onResize: (width: number) => void;
  onReset: () => void;
}) {
  const drag = useRef<{ x: number; width: number } | null>(null);
  const [dragging, setDragging] = useState(false);

  const stopDrag = (target: HTMLDivElement, pointerId: number) => {
    if (!drag.current) return;
    drag.current = null;
    setDragging(false);
    if (target.hasPointerCapture?.(pointerId)) target.releasePointerCapture(pointerId);
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the sidebar"
      aria-valuemin={RAIL_MIN_WIDTH}
      aria-valuemax={maxWidth}
      aria-valuenow={width}
      title="Drag to resize, or double-click to reset"
      data-rail-divider=""
      data-dragging={dragging ? "" : undefined}
      tabIndex={0}
      className="no-drag group absolute inset-y-0 -right-1 z-20 w-2 cursor-col-resize select-none outline-none max-[760px]:hidden"
      onDoubleClick={onReset}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        event.preventDefault();
        drag.current = { x: event.clientX, width };
        setDragging(true);
        event.currentTarget.setPointerCapture?.(event.pointerId);
      }}
      onPointerMove={(event) => {
        if (!drag.current) return;
        onResize(drag.current.width + (event.clientX - drag.current.x));
      }}
      onPointerUp={(event) => stopDrag(event.currentTarget, event.pointerId)}
      onPointerCancel={(event) => stopDrag(event.currentTarget, event.pointerId)}
      onLostPointerCapture={() => {
        drag.current = null;
        setDragging(false);
      }}
      onKeyDown={(event) => {
        if (event.key === "Home") {
          event.preventDefault();
          onReset();
          return;
        }
        const step = { ArrowLeft: -KEY_STEP, ArrowRight: KEY_STEP }[event.key];
        if (step === undefined) return;
        event.preventDefault();
        onResize(width + step);
      }}
    >
      <span
        aria-hidden="true"
        className={cn(
          "mx-auto my-4 block h-[calc(100%-32px)] w-px rounded-full transition-colors duration-150",
          dragging ? "bg-ink-3" : "bg-transparent group-hover:bg-hair group-focus-visible:bg-ink",
        )}
      />
    </div>
  );
}
