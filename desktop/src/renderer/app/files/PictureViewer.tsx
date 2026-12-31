// A picture seen on its own, large over the app; documents open in the side pane instead
// (docs/adr/2026-10-12-file-previews-open-in-a-side-pane-beside-the-chat.md).
import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useChatExtras } from "../../api/chat-extras";
import { type DrawnPicture, PREVIEW_READ } from "../../api/files";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import type { MarkupOutput } from "../../lib/image-markup";
import { cn } from "../../lib/utils";
import { useBoxHandles } from "../session/box-handle";
import { ImageMarkupStage } from "./ImageMarkupStage";

export interface ViewedPicture {
  /** Stable across renders: where its bytes are read from. */
  key: string;
  name: string;
  mediaType: string;
  read: () => Promise<Uint8Array | DrawnPicture>;
  /** The file's own bytes, which Download saves, when `read` gives the engine's drawing of it. */
  original?: () => Promise<Uint8Array>;
}

/**
 * The picture's bytes, read once; `attach` puts them on an <img> as a local URL, freed when it
 * goes.
 */
export function usePicture(picture: ViewedPicture | null): {
  attach: (shown: HTMLImageElement | null) => (() => void) | undefined;
  bytes: Uint8Array | undefined;
  failed: boolean;
} {
  const read = useQuery({
    queryKey: ["picture-bytes", picture?.key ?? ""],
    enabled: picture !== null,
    queryFn: async (): Promise<DrawnPicture> => {
      const got = picture ? await picture.read() : new Uint8Array();
      return ArrayBuffer.isView(got) ? { bytes: got, mediaType: picture?.mediaType ?? "" } : got;
    },
    ...PREVIEW_READ,
  });
  const bytes = read.data?.bytes;
  const mediaType = read.data?.mediaType ?? "";
  const attach = (shown: HTMLImageElement | null) => {
    if (!shown || !bytes) return;
    const local = URL.createObjectURL(new Blob([new Uint8Array(bytes)], { type: mediaType }));
    shown.src = local;
    return () => {
      shown.removeAttribute("src");
      URL.revokeObjectURL(local);
    };
  };
  return { attach, bytes, failed: read.isError };
}

export function PictureViewer({
  pictures,
  at,
  onClose,
  onMarkup,
  initialMode = "view",
}: {
  pictures: readonly ViewedPicture[];
  at: number;
  onClose: () => void;
  onMarkup?: ((output: MarkupOutput, at: number) => void) | undefined;
  initialMode?: "view" | "markup" | undefined;
}) {
  const [shown, setShown] = useState(Math.min(at, pictures.length - 1));
  const boxHandles = useBoxHandles();
  const takesFiles = useChatExtras().messageFiles;
  const applyMarkup: ((output: MarkupOutput, index: number) => void) | null =
    onMarkup ??
    (boxHandles && takesFiles
      ? (output) => {
          boxHandles.stageMarkup(output.file, output.prompt);
          onClose();
        }
      : null);
  const [markupMode, setMarkupMode] = useState(initialMode === "markup" && applyMarkup !== null);
  const picture = pictures[shown] ?? null;
  const { attach, bytes, failed } = usePicture(picture);
  const { stage, ...zoom } = useZoom();
  const several = pictures.length > 1;
  const { reset } = zoom;
  const step = (by: number) => {
    reset();
    setShown((now) => (now + by + pictures.length) % pictures.length);
  };
  const exitMarkup = () => setMarkupMode(false);
  useViewerKeys(onClose, several ? step : null, zoom, markupMode, exitMarkup);
  const captionId = useId();
  if (!picture) return null;
  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label={picture.name}
      className="fixed inset-0 z-50 flex flex-col bg-paper/95 text-ink backdrop-blur-md"
      onClick={(event) => {
        if (event.target === event.currentTarget && !markupMode) onClose();
      }}
    >
      <ViewerHead
        picture={picture}
        place={several ? `${shown + 1} of ${pictures.length}` : ""}
        bytes={bytes}
        canMarkup={applyMarkup !== null && !markupMode}
        onStartMarkup={() => setMarkupMode(true)}
        onClose={onClose}
      />
      {markupMode && applyMarkup ? (
        <ImageMarkupStage
          key={picture.key}
          name={picture.name}
          mediaType={picture.mediaType}
          bytes={bytes}
          attach={attach}
          failed={failed}
          captionId={captionId}
          onCancel={exitMarkup}
          onApply={(output) => applyMarkup(output, shown)}
        />
      ) : (
        <>
          <figure aria-labelledby={captionId} className="m-0 flex min-h-0 flex-1 flex-col">
            <div
              ref={stage}
              className={cn(
                "relative min-h-0 flex-1 overflow-hidden",
                zoom.panning ? "cursor-grabbing" : zoom.zoomed ? "cursor-grab" : "",
              )}
              onClick={(event) => {
                if (event.target === event.currentTarget && !zoom.zoomed) onClose();
              }}
              onPointerDown={zoom.grab}
              onPointerMove={zoom.drag}
              onPointerUp={zoom.letGo}
              onPointerCancel={zoom.letGo}
            >
              {failed ? (
                <p
                  role="status"
                  className="absolute inset-0 m-auto h-fit text-center text-meta text-ink-2"
                >
                  Atlas couldn&apos;t open this picture.
                </p>
              ) : bytes ? (
                <img
                  key={picture.key}
                  ref={attach}
                  alt={picture.name}
                  draggable={false}
                  data-zoomed={zoom.zoomed ? "true" : "false"}
                  title={zoom.zoomed ? "Click to fit" : "Click to zoom in"}
                  onClick={(event) => {
                    event.stopPropagation();
                    zoom.toggle(event);
                  }}
                  onLoad={(event) =>
                    zoom.measure(
                      event.currentTarget.naturalWidth,
                      event.currentTarget.naturalHeight,
                    )
                  }
                  style={zoom.placed}
                  className={cn(
                    "absolute top-1/2 left-1/2 max-w-none rounded-[10px] bg-paper-2 shadow-(--shadow-pop) select-none",
                    !zoom.panning && "transition-[width,height] duration-150",
                    zoom.panning
                      ? "cursor-grabbing"
                      : zoom.zoomed
                        ? "cursor-zoom-out"
                        : "cursor-zoom-in",
                  )}
                />
              ) : (
                <p
                  role="status"
                  className="absolute inset-0 m-auto h-fit text-center text-meta text-ink-2"
                >
                  Opening the picture
                </p>
              )}
              {several && <Steps onStep={step} />}
            </div>
            <figcaption
              id={captionId}
              className="flex-none truncate px-6 pt-3 text-center text-meta text-ink-2"
            >
              {picture.name}
            </figcaption>
          </figure>
          <ZoomBar zoom={zoom} />
        </>
      )}
    </div>,
    document.body,
  );
}

function useViewerKeys(
  onClose: () => void,
  step: ((by: number) => void) | null,
  zoom: Zoom,
  markupMode: boolean,
  onExitMarkup: () => void,
) {
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        if (markupMode) onExitMarkup();
        else onClose();
        return;
      }
      if (markupMode) return;
      const target = event.target;
      if (
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        (target instanceof HTMLElement && target.isContentEditable)
      ) {
        return;
      }
      if (step && event.key === "ArrowRight") step(1);
      else if (step && event.key === "ArrowLeft") step(-1);
      else if (event.key === "+" || event.key === "=") zoom.by(ZOOM_STEP);
      else if (event.key === "-") zoom.by(1 / ZOOM_STEP);
      else if (event.key === "0") zoom.reset();
    };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, [onClose, step, zoom, markupMode, onExitMarkup]);
}

function ViewerHead({
  picture,
  place,
  bytes,
  canMarkup,
  onStartMarkup,
  onClose,
}: {
  picture: ViewedPicture;
  place: string;
  bytes: Uint8Array | undefined;
  canMarkup: boolean;
  onStartMarkup: () => void;
  onClose: () => void;
}) {
  const download = async () => {
    if (!bytes) return;
    const done = await (picture.original ? picture.original() : Promise.resolve(bytes))
      .then((saved) => window.atlas.files.saveToDownloads(picture.name, saved))
      .catch(() => null);
    toast(done ? "Saved to Downloads." : "Atlas couldn't save it to Downloads.");
  };
  return (
    <header className="flex flex-none items-center justify-between gap-3 py-3 pr-5 pl-[88px] text-ink">
      <span className="text-meta tabular-nums text-ink-3">{place}</span>
      <span className="flex flex-none items-center gap-1.5">
        {canMarkup && (
          <Button size="sm" variant="quiet" disabled={!bytes} onClick={onStartMarkup}>
            <Icon name="pen" size="xs" />
            Mark up
          </Button>
        )}
        <Button size="sm" variant="quiet" disabled={!bytes} onClick={() => void download()}>
          <Icon name="download" size="xs" />
          Download
        </Button>
        <Button
          size="icon-sm"
          variant="quiet"
          aria-label="Close picture"
          title="Close (Esc)"
          onClick={onClose}
        >
          <Icon name="x" size="s" />
        </Button>
      </span>
    </header>
  );
}

function Steps({ onStep }: { onStep: (by: number) => void }) {
  return (
    <>
      <Button
        size="icon"
        variant="quiet"
        aria-label="Previous picture"
        className="absolute top-1/2 left-4 -translate-y-1/2"
        onClick={() => onStep(-1)}
      >
        <Icon name="chevl" size="s" />
      </Button>
      <Button
        size="icon"
        variant="quiet"
        aria-label="Next picture"
        className="absolute top-1/2 right-4 -translate-y-1/2"
        onClick={() => onStep(1)}
      >
        <Icon name="chev" size="s" />
      </Button>
    </>
  );
}

const ZOOM_STEP = 1.25;
const MOST_FIT = 2;
const DRAG_THRESHOLD_PX = 5;

type Zoom = Omit<ReturnType<typeof useZoom>, "stage">;

function towardMiddle(
  node: HTMLElement | null,
  event: { clientX: number; clientY: number },
): { x: number; y: number } {
  const box = node?.getBoundingClientRect();
  return box
    ? { x: event.clientX - box.left - box.width / 2, y: event.clientY - box.top - box.height / 2 }
    : { x: 0, y: 0 };
}

function useZoom() {
  const [natural, setNatural] = useState({ width: 0, height: 0 });
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const [view, setView] = useState({ over: 1, pan: { x: 0, y: 0 } });
  const [grabbed, setGrabbed] = useState<{ x: number; y: number } | null>(null);
  const [node, setNode] = useState<HTMLDivElement | null>(null);
  const downAtRef = useRef<{ x: number; y: number } | null>(null);
  const draggedRef = useRef(false);
  useEffect(() => {
    if (!node) return;
    const sized = () => setRoom({ width: node.clientWidth, height: node.clientHeight });
    sized();
    const watching = new ResizeObserver(sized);
    watching.observe(node);
    return () => watching.disconnect();
  }, [node]);
  const fit =
    natural.width > 0 && room.width > 0
      ? Math.min((room.width - 96) / natural.width, (room.height - 48) / natural.height, MOST_FIT)
      : 1;
  const { over, pan } = view;
  const scale = Math.max(fit * over, 0.01);
  const zoomTo = (next: number, around?: { x: number; y: number }) => {
    setView((now) => {
      const clamped = Math.min(Math.max(next, 0.25), 16);
      return {
        over: clamped,
        pan: around
          ? {
              x: around.x - (around.x - now.pan.x) * (clamped / now.over),
              y: around.y - (around.y - now.pan.y) * (clamped / now.over),
            }
          : now.pan,
      };
    });
  };
  const reset = () => setView({ over: 1, pan: { x: 0, y: 0 } });
  const fromMiddle = (event: { clientX: number; clientY: number }) => towardMiddle(node, event);
  useEffect(() => {
    if (!node) return;
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      if (event.ctrlKey || event.metaKey) {
        // A pinch on the trackpad comes as a wheel with ctrl.
        const around = towardMiddle(node, event);
        setView((now) => {
          const next = Math.min(Math.max(now.over * Math.exp(-event.deltaY * 0.01), 0.25), 16);
          return {
            over: next,
            pan: {
              x: around.x - (around.x - now.pan.x) * (next / now.over),
              y: around.y - (around.y - now.pan.y) * (next / now.over),
            },
          };
        });
      } else {
        setView((now) => ({
          ...now,
          pan: { x: now.pan.x - event.deltaX, y: now.pan.y - event.deltaY },
        }));
      }
    };
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  }, [node]);
  return {
    stage: setNode,
    zoomed: over > 1.001,
    panning: grabbed !== null,
    percent: Math.round(scale * 100),
    placed: {
      width: natural.width ? natural.width * scale : undefined,
      height: natural.height ? natural.height * scale : undefined,
      maxHeight: natural.width ? undefined : "calc(100% - 3rem)",
      maxWidth: natural.width ? undefined : "calc(100% - 6rem)",
      transform: `translate(calc(-50% + ${pan.x}px), calc(-50% + ${pan.y}px))`,
    },
    measure: (width: number, height: number) => setNatural({ width, height }),
    by: (factor: number) => zoomTo(over * factor),
    fit: reset,
    actual: () => setView({ over: 1 / fit, pan: { x: 0, y: 0 } }),
    reset,
    toggle: (event: React.MouseEvent) => {
      if (draggedRef.current) {
        draggedRef.current = false;
        return;
      }
      if (over > 1.001) reset();
      else zoomTo(2, fromMiddle(event));
    },
    grab: (event: React.PointerEvent) => {
      if (event.button !== 0) return;
      downAtRef.current = { x: event.clientX, y: event.clientY };
      draggedRef.current = false;
      if (over <= 1.001) return;
      event.currentTarget.setPointerCapture?.(event.pointerId);
      setGrabbed({ x: event.clientX, y: event.clientY });
    },
    drag: (event: React.PointerEvent) => {
      if (
        downAtRef.current &&
        Math.hypot(event.clientX - downAtRef.current.x, event.clientY - downAtRef.current.y) >
          DRAG_THRESHOLD_PX
      ) {
        draggedRef.current = true;
      }
      if (!grabbed) return;
      setView((now) => ({
        ...now,
        pan: {
          x: now.pan.x + event.clientX - grabbed.x,
          y: now.pan.y + event.clientY - grabbed.y,
        },
      }));
      setGrabbed({ x: event.clientX, y: event.clientY });
    },
    letGo: () => {
      setGrabbed(null);
      downAtRef.current = null;
    },
  };
}

function ZoomBar({ zoom }: { zoom: Zoom }) {
  return (
    <div className="flex flex-none justify-center pb-5">
      <div
        role="toolbar"
        aria-label="Zoom"
        className="flex items-center gap-1 rounded-[10px] bg-paper-2 p-1 shadow-(--shadow-raise)"
      >
        <Button
          size="icon-sm"
          variant="ghost"
          aria-label="Zoom out"
          onClick={() => zoom.by(1 / ZOOM_STEP)}
        >
          <Icon name="minus" size="s" />
        </Button>
        <output
          aria-label="Zoom level"
          className="w-12 text-center text-meta tabular-nums text-ink-2"
        >
          {zoom.percent}%
        </output>
        <Button
          size="icon-sm"
          variant="ghost"
          aria-label="Zoom in"
          onClick={() => zoom.by(ZOOM_STEP)}
        >
          <Icon name="plus" size="s" />
        </Button>
        <Button size="sm" variant="ghost" onClick={zoom.fit}>
          Fit to window
        </Button>
        <Button size="sm" variant="ghost" onClick={zoom.actual}>
          Actual size
        </Button>
      </div>
    </div>
  );
}
