// One of the meeting's documents, its brief, write-up or transcript, with a way to try again.
import type { MeetingView } from "../../api/meeting";
import { TryAgain } from "./TryAgain";
import { useRecordingActionsApi } from "../../api/live-meetings";
import { BriefDocument, BriefTab } from "./BriefTab";
import { TranscriptTab } from "./TranscriptTab";
import { WriteUpTab } from "./WriteUpTab";
import { recordUsable, transcriptSaid, writeUpSaid } from "./record-words";
import type { DocKey, DocRow, Who } from "../calendar";

export const SHORT: Record<DocKey, string> = {
  brief: "Brief",
  writeUp: "Write-up",
  transcript: "Transcript",
};

export function Document({
  view,
  row,
  who,
  lead,
  onChanged,
  onVerdict,
  onQuote,
}: {
  view: MeetingView;
  row: DocRow;
  who: readonly Who[];
  lead: boolean;
  onChanged: () => void;
  onVerdict: (verdict: "up" | "down" | null) => void;
  onQuote: ((quote: string | null) => void) | undefined;
}) {
  const record = view.record;
  const usable = recordUsable(record) && (row.key !== "writeUp" || !!record.summary.trim());
  return (
    <section aria-label={SHORT[row.key]} className="flex flex-col gap-2.5 text-row leading-[1.55]">
      {row.key === "brief" ? (
        <BriefTab view={view} row={row} who={who} lead={lead} onChanged={onChanged} />
      ) : row.key === "writeUp" && usable && record ? (
        <WriteUpTab
          record={record}
          meeting={view.meeting.title || "a meeting"}
          meetingId={view.meeting.id}
          writeUpId={view.meeting.recording?.writeUp?.documentId ?? null}
          retainedChat={Boolean(
            view.meeting.flags?.transcriptOnly || view.meeting.flags?.retainedChat,
          )}
          onChanged={onChanged}
          onVerdict={onVerdict}
          onQuote={onQuote}
        />
      ) : row.key === "writeUp" && view.meeting.recording?.writeUp?.documentId ? (
        <BriefDocument id={view.meeting.recording.writeUp.documentId} meetingId={view.meeting.id} />
      ) : !usable || !record ? (
        <p
          className={
            row.state === "drafting" || record?.writeUp?.writing ? "working m-0" : "m-0 text-ink-3"
          }
        >
          {row.key === "writeUp" ? writeUpSaid(row, record) : transcriptSaid(row, record)}
        </p>
      ) : (
        <TranscriptTab record={record} who={who} onChanged={onChanged} />
      )}
      {(row.key === "transcript" || row.key === "writeUp") &&
        record?.transcript?.state === "failed" && (
          <RetryTranscript recordId={record.id} onChanged={onChanged} />
        )}
      {row.key === "writeUp" && row.why === "failed" && record && !record.writeUp?.failed && (
        <RetryWriteUp recordId={record.id} onChanged={onChanged} />
      )}
    </section>
  );
}

function RetryTranscript({ recordId, onChanged }: { recordId: string; onChanged: () => void }) {
  const { retryRecording } = useRecordingActionsApi();
  return (
    <TryAgain
      retry={retryRecording ? () => retryRecording(recordId) : null}
      failed="Atlas couldn't retry this transcript yet."
      onChanged={onChanged}
    >
      Try transcription again
    </TryAgain>
  );
}

function RetryWriteUp({ recordId, onChanged }: { recordId: string; onChanged: () => void }) {
  const { retryWriteUp } = useRecordingActionsApi();
  return (
    <TryAgain
      retry={retryWriteUp ? () => retryWriteUp(recordId) : null}
      failed="Atlas couldn't start the write-up again yet."
      onChanged={onChanged}
      className="self-start"
    />
  );
}
