// A Canvas's live sources in the side pane: asks before reading connectors, then reads on open and
// Refresh, handed to the frame.
import { useRepZone } from "../../api/settings";
import { clockIn } from "../../lib/time";
import { useQueries } from "@tanstack/react-query";
import { type RefObject, useEffect, useRef, useState } from "react";
import type {
  CanvasImageResult,
  CanvasLiveConsent,
  CanvasSourceView,
  CanvasView,
} from "../../../contract/generated";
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
  files: Pick<FilesApi, "refreshCanvas" | "allowCanvasLive" | "canvasImage">,
  canvas: CanvasView,
  frame: RefObject<HTMLIFrameElement | null>,
) {
  const fileId = canvas.file_id;
  const given = canvas.sources ?? NONE;
  const pictures = usePictures(files, canvas);
  const [read, setRead] = useState<readonly CanvasSourceView[]>([]);
  const [reading, setReading] = useState(false);
  const [allowedFileId, setAllowedFileId] = useState<string | null>(null);
  const inFlight = useRef(false);
  const lastPress = useRef(-Infinity);
  const autoReadFor = useRef<string | null>(null);
  const hasSources = given.length > 0;
  const consent: CanvasLiveConsent = allowedFileId === fileId ? "allowed" : canvas.live_consent;
  const canRead = hasSources && consent === "allowed";
  const autoRead = hasSources && canvas.live_consent === "allowed";
  const live = newer(given, read);
  const startRefresh = () => {
    if (inFlight.current) return;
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
  const allowLive = () => {
    if (!hasSources || inFlight.current) return;
    inFlight.current = true;
    autoReadFor.current = fileId;
    setReading(true);
    files
      .allowCanvasLive(fileId)
      .then((answer) => {
        setRead(answer.sources);
        setAllowedFileId(fileId);
      })
      .catch(() => {
        autoReadFor.current = null;
      })
      .finally(() => {
        inFlight.current = false;
        setReading(false);
      });
  };
  useEffect(() => {
    if (!autoRead || autoReadFor.current === fileId) return;
    autoReadFor.current = fileId;
    // eslint-disable-next-line react-you-might-not-need-an-effect/no-derived-state -- asks the engine to read the Canvas's sources on open when already consented: work, not derived state
    startRefresh();
  }, [autoRead, fileId, startRefresh]);
  const refresh = () => {
    if (!canRead || performance.now() - lastPress.current < REFRESH_EVERY_MS) return;
    lastPress.current = performance.now();
    startRefresh();
  };
  const tell = (to: Window | null | undefined) => {
    if (hasSources)
      to?.postMessage({ atlasCanvas: { kind: "sources", sources: sourcesForFrame(live) } }, "*");
    if (Object.keys(pictures).length)
      to?.postMessage({ atlasCanvas: { kind: "pictures", pictures } }, "*");
  };
  useEffect(() => tell(frame.current?.contentWindow), [tell, frame]);
  return { live, reading, refresh, allowLive, consent, tell, hasSources, pictures };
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
    if (!fresh) return source;
    if (source.kind === "routine") {
      return (fresh.as_of ?? 0) > (source.as_of ?? 0) ? fresh : source;
    }
    return (fresh.as_of ?? 0) >= (source.as_of ?? 0) ? fresh : source;
  });
}

function connectorList(sources: readonly CanvasSourceView[]): string {
  const names = [
    ...new Set(
      sources
        .filter((source) => source.kind === "connector")
        .map((source) => source.connector?.trim() ?? "")
        .filter(Boolean),
    ),
  ];
  if (names.length === 0) return "your connected apps";
  if (names.length === 1) return names[0] ?? "your connected apps";
  if (names.length === 2) return `${names[0]} and ${names[1]}`;
  return `${names.slice(0, -1).join(", ")}, and ${names[names.length - 1]}`;
}

export function LiveBar({
  live,
  consent,
  reading,
  refresh,
  allowLive,
}: {
  live: readonly CanvasSourceView[];
  consent: CanvasLiveConsent;
  reading: boolean;
  refresh: () => void;
  allowLive: () => void;
}) {
  const zone = useRepZone();
  if (consent === "needed" || consent === "changed") {
    const connectors = connectorList(live);
    return (
      <div
        role="region"
        aria-label="Live data permission"
        className="flex flex-wrap items-center gap-3 rounded-paper bg-paper-2 px-3.5 py-2.5 shadow-line"
      >
        <div className="min-w-0 flex-1">
          <p className="m-0 text-meta font-medium text-ink">
            This page wants to read live data from {connectors}
          </p>
          {consent === "changed" && (
            <p className="m-0 text-faint text-ink-3">This page changed and asks again.</p>
          )}
        </div>
        <Button variant="primary" size="sm" disabled={reading} onClick={allowLive}>
          {reading ? "Reading…" : "Allow live data"}
        </Button>
      </div>
    );
  }
  const latest = Math.max(0, ...live.map((source) => source.as_of ?? 0));
  const failed = live.find((source) => source.error);
  return (
    <div className="flex items-center gap-2 text-meta text-ink-3">
      <span role="status">
        {reading
          ? "Reading the latest"
          : latest
            ? `Updated ${clockIn(latest * 1000, zone)}`
            : "Not read yet"}
      </span>
      {failed?.error && !reading && <span className="text-ink-2">· {failed.error}</span>}
      {consent === "allowed" && (
        <Button variant="quiet" size="sm" className="ml-auto" disabled={reading} onClick={refresh}>
          Refresh
        </Button>
      )}
    </div>
  );
}
