// A card's live look at a cloud computer or Atlas's Chrome, 16:10 and view-only.
import { useStore } from "@nanostores/react";
import { useEffect, useRef } from "react";
import { useEngine } from "../../api/engine-context";
import { every } from "../../lib/timers";
import { useScreenStore } from "../../store/screen";
import { useScreenStream } from "./screen-stream";
import { isCloudComputer, pictureOf, placeWords } from "./screen-words";

const PILL =
  "pointer-events-none rounded-[10px] bg-black/85 px-3 py-1.5 text-meta font-bold text-white";

export function ScreenPreview({
  sessionId,
  taskId = null,
  inControl,
  onTakeOver,
}: {
  sessionId: string | null;
  taskId?: string | null;
  inControl: boolean;
  onTakeOver: () => void;
}) {
  const engine = useEngine();
  const screen = useScreenStore();
  const drawing = useStore(screen.$drawing);
  const place = useStore(screen.$screen);
  const mirrored = drawing !== null && drawing.sessionId === sessionId;
  const target = useRef<HTMLDivElement>(null);
  useScreenStream(
    engine,
    screen,
    { sessionId, taskId },
    target,
    mirrored ? null : pictureOf(place),
    { shared: false, maxScale: 1 },
  );
  return (
    <div className="group relative aspect-[16/10] w-full overflow-hidden rounded-inset bg-[#121117]">
      {mirrored ? (
        <Mirror canvas={drawing.canvas} />
      ) : (
        <div ref={target} className="absolute inset-0" />
      )}
      {inControl ? (
        <span className="absolute inset-0 grid place-items-center">
          <span className={PILL}>You&apos;re in control</span>
        </span>
      ) : (
        <button
          type="button"
          aria-label={
            isCloudComputer(place)
              ? "Take over the cloud computer"
              : `Take over ${placeWords(place.browser).name}`
          }
          onClick={onTakeOver}
          className="absolute inset-0 grid cursor-pointer place-items-center outline-none focus-visible:shadow-[inset_0_0_0_2px_var(--color-ink)]"
        >
          <span
            aria-hidden="true"
            className={`${PILL} opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100`}
          >
            Take over
          </span>
        </button>
      )}
    </div>
  );
}

function Mirror({ canvas }: { canvas: HTMLCanvasElement | null }) {
  const copy = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const shown = copy.current;
    if (!shown || !canvas) return;
    const paint = () => {
      if (canvas.width <= 0 || canvas.height <= 0) return;
      if (shown.width !== canvas.width || shown.height !== canvas.height) {
        shown.width = canvas.width;
        shown.height = canvas.height;
      }
      shown.getContext("2d")?.drawImage(canvas, 0, 0);
    };
    paint();
    return every(150, paint);
  }, [canvas]);
  return (
    <canvas ref={copy} aria-hidden="true" className="absolute inset-0 size-full object-contain" />
  );
}
