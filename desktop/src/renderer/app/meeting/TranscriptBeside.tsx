// The transcript beside what came of the call: its own column, which goes to a line as the
// write-up's words for it, or the recording's shape, are pointed at.
import type { ReactNode, RefObject } from "react";
import type { MeetingRecord } from "../../api/meeting";
import type { Who } from "../calendar";
import { SectionLabel } from "../../components/page";
import { DownloadTranscript, TranscriptTab } from "./TranscriptTab";

export function TranscriptBeside({
  record,
  who,
  lines,
  lit,
  onLit,
  onChanged,
  about,
  tip,
}: {
  record: MeetingRecord;
  who: readonly Who[];
  lines: RefObject<HTMLDivElement | null>;
  lit: number | null;
  onLit: (turn: number | null) => void;
  onChanged: () => void;
  /** What the invite says and the recording's name, over it on the one card. */
  about: ReactNode;
  tip: ReactNode;
}) {
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-paper-2 bg-paper-2 shadow-(--shadow-card)">
      {about}
      <section
        id="meeting-transcript"
        aria-label="Transcript"
        className="flex min-h-0 flex-1 flex-col"
      >
        <div className="flex min-h-12 flex-none items-center justify-between gap-3 px-5 pt-2">
          <SectionLabel>Transcript</SectionLabel>
          <DownloadTranscript recordId={record.id} short />
        </div>
        <div
          ref={lines}
          className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto px-3 pt-1 pb-4 [scrollbar-width:thin]"
          onPointerLeave={() => onLit(null)}
        >
          <div className="flex flex-col gap-2 px-2 empty:hidden">{tip}</div>
          <TranscriptTab record={record} who={who} onChanged={onChanged} beside={{ lit, onLit }} />
        </div>
      </section>
    </div>
  );
}
