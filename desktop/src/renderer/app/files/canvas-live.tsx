// A Canvas's live sources in the side pane (.scratch/live-pages/issues/01), as Grok Bot refreshes a
// Page's: read once as it opens and again on Refresh, at most every 2 s, the newest values handed to
// the frame (`useSource` in the kit draws them), and when they were last read shown beside Refresh.
// A routine's slot set meanwhile arrives with the Canvas's own reread (CanvasFrame's FOLLOW_MS).
import { useQueries } from "@tanstack/react-query";
import { type RefObject, useEffect, useRef, useState } from "react";
import type { CanvasImageResult, CanvasSourceView, CanvasView } from "../../../contract/generated";
import type { AtlasSources } from "../../api/sources";
import { Button } from "../../components/ui/button";

/** The least time between two Refresh presses that read again, as the engine also keeps. */
export const REFRESH_EVERY_MS = 2_000;

/** The values as the kit's runtime takes them: by source id, the value and when it came. */
export function sourcesForFrame(
  sources: readonly CanvasSourceView[],
): Record<string, { value: CanvasSourceView["value"]; asOf: number | null }> {
  return Object.fromEntries(
    sources.map((source) => [source.id, { value: source.value, asOf: source.as_of }]),
  );
}

const NONE: readonly never[] = [];

/** The newest values of `canvas`'s sources (as the Canvas was read, then each read's) and its
 * pictures. The frame hears every change, and once more as it loads. Answers the values and
 * `refresh`. */
export function useLiveSources(
  sources: AtlasSources,
  canvas: CanvasView,
  frame: RefObject<HTMLIFrameElement | null>,
) {
  const fileId = canvas.file_id;
  const given = canvas.sources ?? NONE;
  const pictures = usePictures(sources, canvas);
  const [read, setRead] = useState<readonly CanvasSourceView[]>([]);
  const [reading, setReading] = useState(false);
  const inFlight = useRef(false);
  const lastPress = useRef(-Infinity);
  const hasSources = given.length > 0;
  // A reread of the Canvas (a routine set a slot) can bring values newer than the last read's.
  const live = newer(given, read);
  const readAgain = () => {
    if (!hasSources || inFlight.current) return;
    inFlight.current = true;
    setReading(true);
    sources
      .refreshCanvas(fileId)
      .then((answer) => setRead(answer.sources))
      .catch(() => undefined)
      .finally(() => {
        inFlight.current = false;
        setReading(false);
      });
  };
  // Read once as it opens; a press reads again, presses at least REFRESH_EVERY_MS apart.
  // eslint-disable-next-line react-you-might-not-need-an-effect/no-derived-state -- asks the engine to read the Canvas's sources again: work, not state derived from state
  useEffect(() => readAgain(), [readAgain]);
  const refresh = () => {
    if (performance.now() - lastPress.current < REFRESH_EVERY_MS) return;
    lastPress.current = performance.now();
    readAgain();
  };
  /** Hands `to` (the frame's window) the newest values and the pictures. */
  const tell = (to: Window | null | undefined) => {
    if (hasSources)
      to?.postMessage({ atlasCanvas: { kind: "sources", sources: sourcesForFrame(live) } }, "*");
    if (Object.keys(pictures).length)
      to?.postMessage({ atlasCanvas: { kind: "pictures", pictures } }, "*");
  };
  useEffect(() => tell(frame.current?.contentWindow), [tell, frame]);
  return { live, reading, refresh, tell, hasSources, pictures };
}

/** The pictures `canvas` holds as `data:` addresses, by name, each read once per version of it. */
function usePictures(sources: AtlasSources, canvas: CanvasView): Record<string, string> {
  const images = canvas.images ?? NONE;
  // Kept while the pictures are the same, so the frame is told again only when one changes.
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
      queryFn: () => sources.canvasImage(canvas.canvas_id, image.name),
      staleTime: Infinity,
    })),
    combine,
  });
}

/** Each of `given`'s sources at its newest: the read's value when it came later. */
function newer(
  given: readonly CanvasSourceView[],
  read: readonly CanvasSourceView[],
): readonly CanvasSourceView[] {
  return given.map((source) => {
    const fresh = read.find((each) => each.id === source.id);
    return fresh && (fresh.as_of ?? 0) >= (source.as_of ?? 0) ? fresh : source;
  });
}

/** "Updated 9:41" and Refresh, above a Canvas with sources. */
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
