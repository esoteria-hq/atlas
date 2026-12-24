// Full-screen viewer modal for a meeting's kept shared-screen visuals.
import type { MeetingTranscriptTurn, WriteUpVisual } from "../../api/meeting";
import { Icon } from "../../components/icon";
import { Modal } from "../../components/modal";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useMeetingVisual } from "./MeetingVisualCard";
import { formatVisualTime, quoteNearVisual } from "./meeting-visuals";

export function MeetingVisualModal({
  recordingId,
  visuals,
  index,
  turns,
  onIndexChange,
  onClose,
}: {
  recordingId: string;
  visuals: readonly WriteUpVisual[];
  index: number;
  turns: readonly MeetingTranscriptTurn[];
  onIndexChange: (next: number) => void;
  onClose: () => void;
}) {
  const safeIndex = Math.max(0, Math.min(index, visuals.length - 1));
  const visual = visuals[safeIndex];
  const { available, query } = useMeetingVisual(recordingId, visual?.tag ?? "", Boolean(visual));
  if (!visual) return null;

  const title = visual.caption.trim() || "Shared screen";
  const time = formatVisualTime(visual.atSec);
  const quote = quoteNearVisual(turns, visual.atSec);
  const multiple = visuals.length > 1;

  return (
    <Modal
      title={title}
      size="lg"
      onClose={onClose}
      sub={
        <p className="m-0 text-meta text-ink-3">
          Captured at <span className="tabular-nums">{time}</span>
          {" · "}
          Visual <span className="tabular-nums">{safeIndex + 1}</span> of{" "}
          <span className="tabular-nums">{visuals.length}</span>
        </p>
      }
      foot={
        <>
          {multiple && (
            <div className="mr-auto flex items-center gap-2">
              <Button
                variant="quiet"
                disabled={safeIndex <= 0}
                onClick={() => onIndexChange(safeIndex - 1)}
              >
                Previous
              </Button>
              <Button
                variant="quiet"
                disabled={safeIndex >= visuals.length - 1}
                onClick={() => onIndexChange(safeIndex + 1)}
              >
                Next
              </Button>
            </div>
          )}
          <Button variant="primary" onClick={onClose}>
            Done
          </Button>
        </>
      }
    >
      <div className="overflow-hidden rounded-paper bg-paper-2 shadow-line">
        {query.data ? (
          <img
            src={query.data.dataUrl}
            alt={title}
            className="block max-h-[60vh] w-full bg-paper-2 object-contain"
          />
        ) : !available || query.isError ? (
          <div className="flex min-h-[200px] items-center justify-center gap-2 px-5 py-8 text-meta text-ink-3">
            <Icon name="camera" size="s" className="text-ink-4" />
            <span>Atlas couldn't load this visual right now.</span>
          </div>
        ) : (
          <div className="flex min-h-[240px] flex-col justify-center p-6">
            <Skeleton rows={3} height={56} />
          </div>
        )}
      </div>
      {quote && (
        <div className="flex flex-col gap-1 rounded-paper bg-paper px-3.5 py-2.5 text-meta shadow-line">
          <div className="flex items-center gap-1.5 text-faint text-ink-3">
            <span className="font-medium text-ink-2">{quote.speaker || "Speaker"}</span>
            <span aria-hidden="true">·</span>
            <span className="tabular-nums">{formatVisualTime(quote.atSec)}</span>
          </div>
          <p className="m-0 text-body text-ink">“{quote.text}”</p>
        </div>
      )}
    </Modal>
  );
}
