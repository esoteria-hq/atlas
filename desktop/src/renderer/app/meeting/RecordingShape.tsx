// The recording at the head of what came of it: a lane a voice, ink where it spoke. A stretch says
// its first words under the pointer, and a press goes to them in the transcript.
import { useState } from "react";
import type { MeetingRecord } from "../../api/meeting";
import { useRepZone } from "../../api/settings";
import { cn } from "../../lib/utils";
import { timeOfDay } from "../calendar";
import { turnClock } from "./record-words";
import { shapeOf } from "./recording-shape";
import { VoiceFace } from "./voices";

export function RecordingShape({
  record,
  onTurn,
  lit = null,
  onLit,
}: {
  record: MeetingRecord;
  onTurn: (turn: number) => void;
  /** The line the write-up or the transcript is pointed at on. */
  lit?: number | null | undefined;
  onLit?: ((turn: number | null) => void) | undefined;
}) {
  const zone = useRepZone();
  const [own, setOwn] = useState<number | null>(null);
  const under = own ?? lit;
  const setUnder = (turn: number | null) => {
    setOwn(turn);
    onLit?.(turn);
  };
  const seconds = (record.endedAt - record.startedAt) / 1000;
  const voices = shapeOf(record.turns, seconds);
  if (!voices) return null;
  const minutes = Math.max(1, Math.round(seconds / 60));
  const turn = under === null ? null : record.turns[under];
  return (
    <figure
      aria-label={`${minutes} min recorded. ${voices.map((v) => `${v.name} spoke ${v.share}%`).join(", ")}.`}
      className="m-0 rounded-[14px] bg-paper-2 px-4 pt-3.5 pb-2.5 shadow-(--shadow-card)"
      onPointerLeave={() => setUnder(null)}
    >
      <div aria-hidden="true" className="flex flex-col gap-1.5">
        {voices.map((voice) => (
          <div
            key={voice.name}
            className="grid grid-cols-[128px_minmax(0,1fr)_34px] items-center gap-3"
          >
            <span className="flex min-w-0 items-center gap-2 text-meta text-ink">
              <VoiceFace name={voice.name} />
              <span className="truncate">{voice.name}</span>
            </span>
            <span className="relative h-6 rounded-[6px] bg-paper [background-image:radial-gradient(circle,var(--color-hair)_0.8px,transparent_1.1px)] [background-size:5px_5px]">
              {voice.stretches.map((stretch) => (
                <button
                  key={stretch.turn}
                  data-raw="tile"
                  type="button"
                  tabIndex={-1}
                  onPointerEnter={() => setUnder(stretch.turn)}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => onTurn(stretch.turn)}
                  className={cn(
                    "absolute inset-y-0.5 min-w-[3px] rounded-[4px] bg-ink transition-opacity",
                    under === null ? "opacity-80" : under === stretch.turn ? "" : "opacity-30",
                  )}
                  style={{ left: `${stretch.left}%`, width: `calc(${stretch.width}% - 1px)` }}
                />
              ))}
            </span>
            <span className="text-right text-faint text-ink-3">{voice.share}%</span>
          </div>
        ))}
        <div className="grid grid-cols-[128px_minmax(0,1fr)_34px] gap-3 text-faint text-ink-3">
          <span>{minutes} min</span>
          <span className="flex min-w-0 justify-between gap-3">
            {turn ? (
              <span className="truncate text-ink-2">
                {turnClock(turn.atSec, record.startedAt, zone)} {turn.text}
              </span>
            ) : (
              <>
                <span>{timeOfDay(record.startedAt, zone)}</span>
                <span>{timeOfDay(record.endedAt, zone)}</span>
              </>
            )}
          </span>
        </div>
      </div>
    </figure>
  );
}
