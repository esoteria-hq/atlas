// A meeting's Transcript tab (old Atlas apps/desktop/src/renderer/views/atlas/MeetingDocs.tsx
// `TransDoc`; old Atlas ADR-804, ADR-805): the holes in the recording, then every turn with its time and
// who said it. A speaker's name is pressed to say who they really are; every line from them changes,
// and the write-up can then be written again with the new names, with Undo.
import { type FormEvent, useState } from "react";
import type { MeetingRecord } from "../../api/meeting";
import { useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { toast, toastWithUndo } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { captureCaveats, turnClock } from "./record-words";
import { putBackWriteUp } from "./WriteUpTab";

export function TranscriptTab({
  record,
  onChanged,
}: {
  record: MeetingRecord;
  onChanged: () => void;
}) {
  const sources = useSources();
  const [edit, setEdit] = useState<{ from: string; to: string } | null>(null);
  const [renamed, setRenamed] = useState(false);
  const [busy, setBusy] = useState(false);

  const save = (event: FormEvent) => {
    event.preventDefault();
    const to = edit?.to.trim() ?? "";
    if (!edit || !to || busy) return;
    if (to === edit.from) {
      setEdit(null);
      return;
    }
    setBusy(true);
    sources
      .renameSpeaker(record.id, edit.from, to)
      .then(
        () => {
          toast(`Every line from ${edit.from} now says ${to}.`);
          setEdit(null);
          setRenamed(true);
          onChanged();
        },
        () => toast("Atlas couldn't rename them just now. Try again."),
      )
      .finally(() => setBusy(false));
  };

  return (
    <>
      {sources.downloadTranscript && (
        <div className="flex">
          <Button
            size="sm"
            onClick={() => {
              void sources.downloadTranscript?.(record.id).then(
                () => toast("Transcript saved to Downloads."),
                (error: unknown) =>
                  toast(
                    error instanceof Error
                      ? error.message
                      : "Atlas couldn't download the transcript.",
                  ),
              );
            }}
          >
            Download transcript
          </Button>
        </div>
      )}
      {record.transcriptOnly && record.turns.length === 0 && (
        <p>No speech was found in this recording.</p>
      )}
      {captureCaveats(record, false).map((caveat) => (
        <p key={caveat} className="m-0 text-ink-3">
          {caveat}
        </p>
      ))}
      {edit && <SpeakerForm edit={edit} busy={busy} onEdit={setEdit} onSave={save} />}
      {/* A write-up to rewrite: its parts are here (a transcript-only record has none). */}
      {renamed && !edit && !!record.summary.trim() && (
        <Rewrite recordId={record.id} onDone={() => setRenamed(false)} onChanged={onChanged} />
      )}
      <div className="flex flex-col gap-2">
        {record.turns.map((turn, i) => (
          <p
            key={i}
            className="m-0 grid grid-cols-[48px_110px_1fr] gap-2.5 text-body [contain-intrinsic-size:auto_24px] [content-visibility:auto] [overflow-clip-margin:8px] max-[760px]:grid-cols-[44px_1fr] max-[760px]:[&>span:last-child]:col-span-full"
          >
            <span className="text-faint text-ink-3 tabular-nums">
              {turnClock(turn.atSec, record.startedAt) ?? ""}
            </span>
            <b className="font-medium">
              {turn.speaker && (
                <button
                  type="button"
                  disabled={record.transcriptOnly && turn.speaker === "You"}
                  title={`Not ${turn.speaker}? Say who`}
                  onClick={() => setEdit({ from: turn.speaker ?? "", to: "" })}
                  className="text-left underline decoration-ink-4 decoration-dotted underline-offset-[3px] [@media(hover:hover)]:hover:decoration-ink"
                >
                  {turn.speaker}
                </button>
              )}
            </b>
            <span>{turn.text}</span>
          </p>
        ))}
      </div>
    </>
  );
}

/** Who a speaker really is, typed in place: Save, or Escape to leave it. */
function SpeakerForm({
  edit,
  busy,
  onEdit,
  onSave,
}: {
  edit: { from: string; to: string };
  busy: boolean;
  onEdit: (edit: { from: string; to: string } | null) => void;
  onSave: (event: FormEvent) => void;
}) {
  return (
    <form
      autoComplete="off"
      onSubmit={onSave}
      className="flex min-h-11 items-center gap-1.5 rounded-[10px] py-1 pr-1 pl-3 shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
    >
      <input
        autoFocus
        value={edit.to}
        maxLength={80}
        placeholder={`Who is ${edit.from}?`}
        aria-label={`Who is ${edit.from}`}
        onChange={(event) => onEdit({ ...edit, to: event.target.value })}
        onKeyDown={(event) => event.key === "Escape" && onEdit(null)}
        className="min-w-0 flex-1 bg-transparent text-body outline-none placeholder:text-ink-3"
      />
      <Button
        type="submit"
        variant={edit.to.trim() ? "primary" : "quiet"}
        size="sm"
        disabled={busy || !edit.to.trim()}
        aria-label="Save the name"
        title="Save the name"
      >
        <Icon name="check" size="s" />
        Save
      </Button>
    </form>
  );
}

/** The write-up still uses the old names: Atlas writes it again, with Undo. */
function Rewrite({
  recordId,
  onDone,
  onChanged,
}: {
  recordId: string;
  onDone: () => void;
  onChanged: () => void;
}) {
  const sources = useSources();
  const [busy, setBusy] = useState(false);
  const rewrite = () => {
    setBusy(true);
    sources
      .rewriteWriteUp(recordId)
      .then(
        () => {
          onDone();
          onChanged();
          toastWithUndo(
            "Atlas rewrote the write-up with the new names.",
            {
              label: "Rewrite write-up",
              run: () =>
                void putBackWriteUp(
                  sources,
                  recordId,
                  onChanged,
                  "Atlas couldn't put the earlier write-up back just now. Try it from the write-up.",
                ),
            },
            { ms: 8000 },
          );
        },
        (error: unknown) =>
          toast(
            error instanceof Error && error.message === "unavailable"
              ? "Rewriting isn't available on this Atlas. The write-up is as it was."
              : "Atlas couldn't rewrite it just now. The write-up is as it was.",
          ),
      )
      .finally(() => setBusy(false));
  };
  return (
    <div className="flex flex-col gap-1.5 rounded-paper px-3.5 py-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <p className="m-0 text-row leading-[1.55]">The write-up still uses the old names.</p>
      <div className="flex">
        <Button keepWidth size="sm" disabled={busy} onClick={rewrite}>
          {busy ? "Rewriting…" : "Rewrite the write-up"}
        </Button>
      </div>
    </div>
  );
}
