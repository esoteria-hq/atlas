// A Canvas's live sources in the side pane: read as it opens and on Refresh, handed to the frame.
import { useQueries } from "@tanstack/react-query";
import { type RefObject, useEffect, useRef, useState } from "react";
import type { CanvasImageResult, CanvasSourceView, CanvasView } from "../../../contract/generated";
import type { FilesApi } from "../../api/files";
import { Button } from "../../components/ui/button";

export const REFRESH_EVERY_MS = 2_000;

export function sourcesForFrame(
  sources: readonly CanvasSourceView[],
): Record<string, { value: CanvasSourceView["value"]; asOf: number | null }> {
  return Object.fromEntries(
    sources.map((source) => [source.id, { value: source.value, asOf: source.as_of }]),
  );
}

const NONE: readonly never[] = [];

export function useLiveSources(
  files: Pick<FilesApi, "refreshCanvas" | "canvasImage">,
  canvas: CanvasView,
  frame: RefObject<HTMLIFrameElement | null>,
) {
  const fileId = canvas.file_id;
  const given = canvas.sources ?? NONE;
  const pictures = usePictures(files, canvas);
  const [read, setRead] = useState<readonly CanvasSourceView[]>([]);
  const [reading, setReading] = useState(false);
  const inFlight = useRef(false);
  const lastPress = useRef(-Infinity);
  const hasSources = given.length > 0;
  const live = newer(given, read);
  const readAgain = () => {
    if (!hasSources || inFlight.current) return;
    inFlight.current = true;
    setReading(true);
    files
      .refreshCanvas(fileId)
      .then((answer) => setRead(answer.sources))
      .catch(() => undefined)
      .finally(() => {
        inFlight.current = false;
        setReading(false);
      });
  };
  // eslint-disable-next-line react-you-might-not-need-an-effect/no-derived-state -- asks the engine to read the Canvas's sources again: work, not state derived from state
  useEffect(() => readAgain(), [readAgain]);
  const refresh = () => {
    if (performance.now() - lastPress.current < REFRESH_EVERY_MS) return;
    lastPress.current = performance.now();
    readAgain();
  };
  const tell = (to: Window | null | undefined) => {
    if (hasSources)
      to?.postMessage({ atlasCanvas: { kind: "sources", sources: sourcesForFrame(live) } }, "*");
    if (Object.keys(pictures).length)
      to?.postMessage({ atlasCanvas: { kind: "pictures", pictures } }, "*");
  };
  useEffect(() => tell(frame.current?.contentWindow), [tell, frame]);
  return { live, reading, refresh, tell, hasSources, pictures };
}

function usePictures(
  files: Pick<FilesApi, "canvasImage">,
  canvas: CanvasView,
): Record<string, string> {
  const images = canvas.images ?? NONE;
  const combine = (read: { data?: CanvasImageResult | undefined }[]) => {
    const pictures: Record<string, string> = {};
    images.forEach((image, at) => {
      const answer = read[at]?.data;
      if (answer?.data && answer.media_type)
        pictures[image.name] = `data:${answer.media_type};base64,${answer.data}`;
    });
    return pictures;
  };
  return useQueries({
    queries: images.map((image) => ({
      queryKey: ["canvas-image", canvas.canvas_id, image.name, image.digest],
      queryFn: () => files.canvasImage(canvas.canvas_id, image.name),
      staleTime: Infinity,
    })),
    combine,
  });
}

function newer(
  given: readonly CanvasSourceView[],
  read: readonly CanvasSourceView[],
): readonly CanvasSourceView[] {
  return given.map((source) => {
    const fresh = read.find((each) => each.id === source.id);
    return fresh && (fresh.as_of ?? 0) >= (source.as_of ?? 0) ? fresh : source;
  });
}

export function LiveBar({
  live,
  reading,
  refresh,
}: {
  live: readonly CanvasSourceView[];
  reading: boolean;
  refresh: () => void;
}) {
  const latest = Math.max(0, ...live.map((source) => source.as_of ?? 0));
  const failed = live.find((source) => source.error);
  return (
    <div className="flex items-center gap-2 text-meta text-ink-3">
      <span role="status">
        {reading
          ? "Reading the latest"
          : latest
            ? `Updated ${new Date(latest * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })}`
            : "Not read yet"}
      </span>
      {failed?.error && !reading && <span className="text-ink-2">· {failed.error}</span>}
      <Button variant="quiet" size="sm" className="ml-auto" disabled={reading} onClick={refresh}>
        Refresh
      </Button>
    </div>
  );
}
