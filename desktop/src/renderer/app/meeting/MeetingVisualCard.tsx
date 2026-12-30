// A shared-screen visual shown inline under a summary bullet or as a compact pill.
import { useQuery } from "@tanstack/react-query";
import type { WriteUpVisual } from "../../api/meeting";
import { useMeetingsApi } from "../../api/live-meetings";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { formatVisualTime } from "./meeting-visuals";

export type VisualDensity = "inline" | "compact";

/** Lazily loads one shared-screen visual from the engine and caches it for the session. */
export function useMeetingVisual(recordingId: string, tag: string, enabled = true) {
  const meetingsApi = useMeetingsApi();
  const fetchVisual = meetingsApi.recordingVisual;
  return {
    available: Boolean(fetchVisual),
    query: useQuery({
      queryKey: ["meeting-visual", recordingId, tag],
      queryFn: () => {
        if (!fetchVisual) return Promise.reject(new Error("Visual preview unavailable."));
        return fetchVisual(recordingId, tag);
      },
      enabled: enabled && Boolean(fetchVisual),
      staleTime: Infinity,
      retry: false,
    }),
  };
}

export function MeetingVisualCard({
  recordingId,
  visual,
  density = "inline",
  onOpen,
}: {
  recordingId: string;
  visual: WriteUpVisual;
  density?: VisualDensity;
  onOpen: () => void;
}) {
  const caption = visual.caption.trim() || "Shared screen";
  const time = formatVisualTime(visual.atSec);
  const { available, query } = useMeetingVisual(recordingId, visual.tag, density === "inline");

  if (density === "compact") {
    return (
      <button
        type="button"
        data-raw="chip"
        onClick={onOpen}
        aria-label={`View ${caption} at ${time}`}
        className="inline-flex max-w-full cursor-pointer items-center gap-1.5 rounded-[6px] bg-paper-3 px-2.5 py-1 text-left text-faint text-ink-2 shadow-line transition-[background-color,box-shadow] duration-150 hover:bg-paper-2 hover:shadow-edge focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
      >
        <Icon name="camera" size="xs" className="text-ink-3" />
        <span className="flex-none font-medium tabular-nums text-ink">{time}</span>
        <span className="truncate">{caption}</span>
      </button>
    );
  }

  return (
    <figure className="m-0 overflow-hidden rounded-paper bg-paper shadow-line">
      <button
        type="button"
        data-raw="tile"
        onClick={onOpen}
        aria-label={`View ${caption} full screen`}
        className="block w-full cursor-pointer overflow-hidden bg-paper-2 text-left transition-shadow duration-150 hover:shadow-edge focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink"
      >
        {query.data ? (
          <img
            src={query.data.dataUrl}
            alt={caption}
            className="block max-h-[320px] w-full bg-paper-2 object-contain"
          />
        ) : !available || query.isError ? (
          <div className="flex min-h-[120px] items-center justify-center gap-2 px-4 py-6 text-meta text-ink-3">
            <Icon name="camera" size="s" className="text-ink-4" />
            <span>Preview unavailable for this visual.</span>
          </div>
        ) : (
          <div className="flex min-h-[160px] flex-col justify-center p-4">
            <Skeleton rows={2} height={54} />
          </div>
        )}
      </button>
      <figcaption className="flex flex-wrap items-center justify-between gap-2 border-t border-hair-2 bg-paper px-3 py-2">
        <div className="flex min-w-0 flex-1 items-baseline gap-2 text-faint">
          <span className="flex-none font-medium tabular-nums text-ink">{time}</span>
          <span className="truncate text-ink-2">{caption}</span>
        </div>
        <Button variant="quiet" size="sm" className="flex-none" onClick={onOpen}>
          <Icon name="expand" size="xs" />
          View full screen
        </Button>
      </figcaption>
    </figure>
  );
}
