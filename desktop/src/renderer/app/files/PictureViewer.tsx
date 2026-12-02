// A picture seen on its own (Grok Bot's viewer): large in the middle of the window over the app,
// blurred and dimmed behind it, its caption under it, Download and close at the top, and ‹ › to
// the other pictures it was shown with. It opens fitted to the window, a small one made larger;
// the zoom bar (− % + Fit 1:1), a pinch or ⌘ and scroll, the + − 0 keys and a double-click zoom
// it, and once larger than the window it is dragged or scrolled around. Escape or a press outside
// it closes it; the arrow keys step. Every picture opens here, wherever it is pressed (a chat, a
// card, Documents, What Atlas did, the rep's Mac); documents open in the side pane
// (docs/adr/2026-10-12-file-previews-open-in-a-side-pane-beside-the-chat.md, 2026-11-04).
import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { createPortal } from "react-dom";
import { type DrawnPicture, PREVIEW_READ } from "../../api/files";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

/** One picture the viewer can show: what it's called and how to read its bytes. */
export interface ViewedPicture {
  /** Stable across renders: where its bytes are read from. */
  key: string;
  /** Its file's name, which is its caption and the name Download saves it under. */
  name: string;
  mediaType: string;
  /** Its bytes, or the engine's drawing of a picture the app can't draw itself (a HEIC or a
   * TIFF), with the drawing's own type. */
  read: () => Promise<Uint8Array | DrawnPicture>;
  /** The file's own bytes, which Download saves, when `read` gives the engine's drawing of it. */
  original?: () => Promise<Uint8Array>;
}

/** The picture's bytes, read once; `attach` puts them on the <img> it is given as a local URL,
 * released when that element goes. */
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
}: {
  pictures: readonly ViewedPicture[];
  at: number;
  onClose: () => void;
}) {
  const [shown, setShown] = useState(Math.min(at, pictures.length - 1));
  const picture = pictures[shown] ?? null;
  const { attach, bytes, failed } = usePicture(picture);
  const { stage, ...zoom } = useZoom();
  const several = pictures.length > 1;
  const { reset } = zoom;
  const step = (by: number) => {
    reset();
    setShown((now) => (now + by + pictures.length) % pictures.length);
  };
  useViewerKeys(onClose, several ? step : null, zoom);
  const captionId = useId();
  if (!picture) return null;
  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label={picture.name}
      className="fixed inset-0 z-50 flex flex-col bg-[rgba(18,17,23,0.55)] backdrop-blur-md"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <ViewerHead
        picture={picture}
        place={several ? `${shown + 1} of ${pictures.length}` : ""}
        bytes={bytes}
        onClose={onClose}
      />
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
          onDoubleClick={zoom.toggle}
        >
          {failed ? (
            <p
              role="status"
              className="absolute inset-0 m-auto h-fit text-center text-meta text-paper-2"
            >
              Atlas couldn&apos;t open this picture.
            </p>
          ) : bytes ? (
            <img
              key={picture.key}
              ref={attach}
              alt={picture.name}
              draggable={false}
              onLoad={(event) =>
                zoom.measure(event.currentTarget.naturalWidth, event.currentTarget.naturalHeight)
              }
              style={zoom.placed}
              className="absolute top-1/2 left-1/2 max-w-none rounded-[10px] bg-paper-2 shadow-(--shadow-pop) select-none"
            />
          ) : (
            <p
              role="status"
              className="absolute inset-0 m-auto h-fit text-center text-meta text-paper-2"
            >
              Opening the picture
            </p>
          )}
          {several && <Steps onStep={step} />}
        </div>
        <figcaption
          id={captionId}
          className="flex-none truncate px-6 pt-3 text-center text-meta text-paper-2"
        >
          {picture.name}
        </figcaption>
      </figure>
      <ZoomBar zoom={zoom} />
    </div>,
    document.body,
  );
}

/** The viewer's keys: Escape closes, ← → step (with several), + − zoom and 0 fits. Captured
 * first, so Escape closes the picture rather than leaving the page behind it. */
function useViewerKeys(onClose: () => void, step: ((by: number) => void) | null, zoom: Zoom) {
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        onClose();
      } else if (step && event.key === "ArrowRight") step(1);
      else if (step && event.key === "ArrowLeft") step(-1);
      else if (event.key === "+" || event.key === "=") zoom.by(ZOOM_STEP);
      else if (event.key === "-") zoom.by(1 / ZOOM_STEP);
      else if (event.key === "0") zoom.reset();
    };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, [onClose, step, zoom]);
}

/** The viewer's top bar, clear of the window's own buttons at the top left: which of how many,
 * Download (the file itself, never the engine's drawing of it) and close. */
function ViewerHead({
  picture,
  place,
  bytes,
  onClose,
}: {
  picture: ViewedPicture;
  place: string;
  bytes: Uint8Array | undefined;
  onClose: () => void;
}) {
  const download = async () => {
    if (!bytes) return;
    const done = await (picture.original ? picture.original() : Promise.resolve(bytes))
      .then((saved) => window.atlas.files.saveToDownloads(picture.name, saved))
      .catch(() => false);
    toast(done ? "Saved to Downloads." : "Atlas couldn't save it to Downloads.");
  };
  return (
    <header className="flex flex-none items-center justify-between gap-3 py-3 pr-5 pl-[88px] text-paper-2">
      <span className="text-meta tabular-nums opacity-70">{place}</span>
      <span className="flex flex-none items-center gap-1.5">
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

/** ‹ and › to the pictures shown with this one. */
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
/** The most a picture is made larger than its own size to fit the window: more looks blurred. */
const MOST_FIT = 2;

type Zoom = Omit<ReturnType<typeof useZoom>, "stage">;

/** Where a pointer is from the middle of the stage, where the picture is centred. */
function towardMiddle(
  node: HTMLElement | null,
  event: { clientX: number; clientY: number },
): { x: number; y: number } {
  const box = node?.getBoundingClientRect();
  return box
    ? { x: event.clientX - box.left - box.width / 2, y: event.clientY - box.top - box.height / 2 }
    : { x: 0, y: 0 };
}

/** How the picture sits: its own size (`natural`), the room it has, the scale that fits it, and
 * the rep's zoom over that and how far they moved it. */
function useZoom() {
  const [natural, setNatural] = useState({ width: 0, height: 0 });
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const [over, setOver] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [grabbed, setGrabbed] = useState<{ x: number; y: number } | null>(null);
  const [node, setNode] = useState<HTMLDivElement | null>(null);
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
  const scale = Math.max(fit * over, 0.01);
  const zoomTo = (next: number, around?: { x: number; y: number }) => {
    setOver((now) => {
      const clamped = Math.min(Math.max(next, 0.25), 16);
      if (around) {
        // The point under the pointer stays under it.
        setPan((at) => ({
          x: around.x - (around.x - at.x) * (clamped / now),
          y: around.y - (around.y - at.y) * (clamped / now),
        }));
      }
      return clamped;
    });
  };
  const reset = () => {
    setOver(1);
    setPan({ x: 0, y: 0 });
  };
  const fromMiddle = (event: { clientX: number; clientY: number }) => towardMiddle(node, event);
  useEffect(() => {
    if (!node) return;
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      if (event.ctrlKey || event.metaKey) {
        // A pinch on the trackpad comes as a wheel with ctrl.
        setOver((now) => {
          const next = Math.min(Math.max(now * Math.exp(-event.deltaY * 0.01), 0.25), 16);
          const around = towardMiddle(node, event);
          setPan((at) => ({
            x: around.x - (around.x - at.x) * (next / now),
            y: around.y - (around.y - at.y) * (next / now),
          }));
          return next;
        });
      } else setPan((at) => ({ x: at.x - event.deltaX, y: at.y - event.deltaY }));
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
    actual: () => {
      setPan({ x: 0, y: 0 });
      setOver(1 / fit);
    },
    reset,
    toggle: (event: React.MouseEvent) => (over > 1.001 ? reset() : zoomTo(2, fromMiddle(event))),
    grab: (event: React.PointerEvent) => {
      if (over <= 1.001 || event.button !== 0) return;
      event.currentTarget.setPointerCapture?.(event.pointerId);
      setGrabbed({ x: event.clientX, y: event.clientY });
    },
    drag: (event: React.PointerEvent) => {
      if (!grabbed) return;
      setPan((at) => ({
        x: at.x + event.clientX - grabbed.x,
        y: at.y + event.clientY - grabbed.y,
      }));
      setGrabbed({ x: event.clientX, y: event.clientY });
    },
    letGo: () => setGrabbed(null),
  };
}

/** − % + Fit 1:1, under the picture. */
function ZoomBar({ zoom }: { zoom: Zoom }) {
  return (
    <div className="flex flex-none justify-center pb-5">
      <div
        role="toolbar"
        aria-label="Zoom"
        className="flex items-center gap-1 rounded-full bg-paper-2 p-1 shadow-(--shadow-raise)"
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
