// A meeting's Transcript tab: the holes in the recording, then each turn with its time and speaker.
import { type FormEvent, useState } from "react";
import type { MeetingRecord } from "../../api/meeting";
import { useMeetingsApi, useRecordingActionsApi } from "../../api/live-meetings";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { toast, toastWithUndo } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { Who } from "../calendar";
import { firstNameOf } from "../rolodex";
import { captureCaveats, recordUsable, turnClock } from "./record-words";
import { unnamedVoice, VoiceFace } from "./voices";
import { putBackWriteUp } from "./WriteUpTab";

const LINE =
  "m-0 grid grid-cols-[48px_136px_1fr] items-baseline gap-2.5 text-body [contain-intrinsic-size:auto_24px] [content-visibility:auto] [overflow-clip-margin:8px] max-[760px]:grid-cols-[44px_1fr] max-[760px]:[&>span:last-child]:col-span-full";
const BESIDE =
  "m-0 grid grid-cols-[40px_minmax(0,1fr)] gap-x-2.5 gap-y-1 rounded-[10px] px-2 py-1.5 text-body leading-[1.5] transition-colors duration-150 data-lit:bg-paper-3 [&>b]:col-start-2 [&>b]:row-start-1 [&>b+span]:col-start-2 [&>span:first-child]:pt-0.5";

export function TranscriptTab({
  record,
  who,
  onChanged,
  beside,
}: {
  record: MeetingRecord;
  /** Who was on the call: whose voice an unnamed one may be. */
  who: readonly Who[];
  onChanged: () => void;
  /** In a column beside the write-up: narrower, and the line the two share is lit. */
  beside?: { lit: number | null; onLit: (turn: number | null) => void } | undefined;
}) {
  const meetingsApi = useMeetingsApi();
  const usable: boolean = recordUsable(record);
  const [edit, setEdit] = useState<{ from: string; to: string } | null>(null);
  const [renamed, setRenamed] = useState(false);
  const [busy, setBusy] = useState(false);

  const zone = useRepZone();
  const { guests, sole } = unnamedVoice(record, who);
  const [guest] = guests;
  const save = (event: FormEvent) => {
    event.preventDefault();
    const to = edit?.to.trim() ?? "";
    if (!edit || !to || busy) return;
    if (to === edit.from) {
      setEdit(null);
      return;
    }
    rename(edit.from, to);
  };
  const rename = (from: string, to: string) => {
    if (busy) return;
    setBusy(true);
    meetingsApi
      .renameSpeaker(record.id, from, to)
      .then(
        () => {
          toast(`Every line from ${from} now says ${to}.`);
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
      {!usable && <DownloadTranscript recordId={record.id} />}
      {record.transcript?.only && record.turns.length === 0 && (
        <p>No speech was found in this recording.</p>
      )}
      {captureCaveats(record, false).map((caveat) => (
        <p key={caveat} className="m-0 text-ink-3">
          {caveat}
        </p>
      ))}
      {edit && (
        <SpeakerForm
          edit={edit}
          names={guests}
          busy={busy}
          onEdit={setEdit}
          onSave={save}
          onName={(name) => rename(edit.from, name)}
        />
      )}
      {renamed && !edit && !!record.summary.trim() && (
        <Rewrite recordId={record.id} onDone={() => setRenamed(false)} onChanged={onChanged} />
      )}
      <div className={cn("flex flex-col", !beside && "gap-2")}>
        {record.turns.map((turn, i) => (
          <p
            key={i}
            id={`turn-${i}`}
            data-lit={beside?.lit === i ? "" : undefined}
            onPointerEnter={beside && (() => beside.onLit(i))}
            className={cn(
              beside ? BESIDE : LINE,
              beside && turn.speaker === record.turns[i - 1]?.speaker && "[&>b]:hidden",
            )}
          >
            <span className="text-faint text-ink-3 tabular-nums">
              {turnClock(turn.atSec, record.startedAt, zone) ?? ""}
            </span>
            <b className="flex items-center gap-2 font-medium">
              {turn.speaker && (
                // A voice shows its face where it takes over; its next lines keep the space.
                <VoiceFace
                  name={turn.speaker}
                  className={cn(
                    "max-[760px]:hidden",
                    turn.speaker === record.turns[i - 1]?.speaker && "invisible",
                  )}
                />
              )}
              {turn.speaker && (
                <button
                  type="button"
                  disabled={record.transcript?.only && turn.speaker === "You"}
                  title={`Not ${turn.speaker}? Say who`}
                  onClick={() => setEdit({ from: turn.speaker ?? "", to: "" })}
                  className="text-left underline decoration-ink-4 decoration-dotted underline-offset-[3px] [@media(hover:hover)]:hover:decoration-ink"
                >
                  {turn.speaker}
                </button>
              )}
              {guest &&
                turn.speaker === sole &&
                record.turns.findIndex((one) => one.speaker === sole) === i && (
                  <Button
                    size="sm"
                    disabled={busy}
                    aria-label={`${turn.speaker} is ${guest}`}
                    onClick={() => rename(turn.speaker ?? "", guest)}
                  >
                    {firstNameOf(guest)}?
                  </Button>
                )}
            </b>
            <span>{turn.text}</span>
          </p>
        ))}
      </div>
    </>
  );
}

export function DownloadTranscript({
  recordId,
  short = false,
}: {
  recordId: string;
  /** Under the transcript's own name, the key says only what it does. */
  short?: boolean;
}) {
  const { downloadTranscript } = useRecordingActionsApi();
  if (!downloadTranscript) return null;
  return (
    <Button
      size="sm"
      variant={short ? "ghost" : undefined}
      aria-label="Download transcript"
      className={short ? undefined : "self-start"}
      onClick={() => {
        void downloadTranscript(recordId).then(
          () => toast("Transcript saved to Downloads."),
          (error: unknown) =>
            toast(
              error instanceof Error ? error.message : "Atlas couldn't download the transcript.",
            ),
        );
      }}
    >
      {short ? "Download" : "Download transcript"}
    </Button>
  );
}

function SpeakerForm({
  edit,
  names,
  busy,
  onEdit,
  onSave,
  onName,
}: {
  edit: { from: string; to: string };
  /** The guests no voice is named for: one press says it is them. */
  names: readonly string[];
  busy: boolean;
  onName: (name: string) => void;
  onEdit: (edit: { from: string; to: string } | null) => void;
  onSave: (event: FormEvent) => void;
}) {
  return (
    <div className="flex flex-col gap-2">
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
      {names.length > 0 && (
        <div role="group" aria-label="Who was on the call" className="flex flex-wrap gap-1.5">
          {names.slice(0, 6).map((name) => (
            <Button key={name} size="sm" disabled={busy} onClick={() => onName(name)}>
              {name}
            </Button>
          ))}
        </div>
      )}
    </div>
  );
}

function Rewrite({
  recordId,
  onDone,
  onChanged,
}: {
  recordId: string;
  onDone: () => void;
  onChanged: () => void;
}) {
  const meetingsApi = useMeetingsApi();
  const [busy, setBusy] = useState(false);
  const rewrite = () => {
    setBusy(true);
    meetingsApi
      .rewriteWriteUp(recordId)
      .then(
        () => {
          onDone();
          onChanged();
          toastWithUndo("Atlas rewrote the write-up with the new names.", {
            label: "Rewrite write-up",
            run: () =>
              void putBackWriteUp(
                meetingsApi,
                recordId,
                onChanged,
                "Atlas couldn't put the earlier write-up back just now. Try it from the write-up.",
              ),
          });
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
