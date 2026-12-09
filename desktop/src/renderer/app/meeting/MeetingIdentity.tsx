// What the user can correct about a recorded meeting, above its tabs: its name.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { MeetingRecord } from "../../api/meeting";
import { useMeetingsApi } from "../../api/live-meetings";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { timeOfDay } from "../calendar";

export function MeetingIdentity({
  meetingId,
  record,
  title,
  scheduled,
  onChanged,
}: {
  meetingId: string;
  record: MeetingRecord;
  title: string;
  scheduled: { start: number; end: number } | null;
  onChanged: () => void;
}) {
  const meetingsApi = useMeetingsApi();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const [naming, setNaming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rename = async () => {
    const name = naming?.replace(/\s+/g, " ").trim();
    if (busy || !name) return;
    setBusy(true);
    setError(null);
    const renamed = await attempt(meetingsApi.renameMeeting(record.id, name));
    if (renamed.ok) {
      void queries.invalidateQueries({ queryKey: ["meetings"] });
      setNaming(null);
      if (renamed.value && renamed.value !== meetingId)
        navigator.go("meeting", { id: renamed.value });
      else onChanged();
    } else setError("Name couldn't be saved. Try again.");
    setBusy(false);
  };
  return (
    <div role="group" aria-label="Meeting details" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          disabled={busy}
          onClick={() => setNaming(/\(detected\)\s*$/i.test(title) ? "" : title)}
        >
          Rename
        </Button>
      </div>
      {naming !== null && (
        <RenameForm naming={naming} busy={busy} onNaming={setNaming} onSave={() => void rename()} />
      )}
      {record.calendar?.alsoOf && (
        <p className="m-0 text-ink-3">
          Another recording of {record.calendar.alsoOf}; the calendar shows the longer one.
        </p>
      )}
      {record.calendar?.gone && (
        <p className="m-0 text-ink-3">This recording’s calendar event is no longer available.</p>
      )}
      <p className="m-0 text-ink-3">
        Recorded {timeOfDay(record.startedAt)} to {timeOfDay(record.endedAt)}.
        {scheduled && ` Scheduled ${timeOfDay(scheduled.start)} to ${timeOfDay(scheduled.end)}.`}
      </p>
      {busy && (
        <span role="status" className="text-ink-3">
          Saving meeting details…
        </span>
      )}
      {error && (
        <p role="alert" className="m-0 text-ink-2">
          {error}
        </p>
      )}
    </div>
  );
}

function RenameForm({
  naming,
  busy,
  onNaming,
  onSave,
}: {
  naming: string;
  busy: boolean;
  onNaming: (name: string | null) => void;
  onSave: () => void;
}) {
  return (
    <form
      className="grid gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        onSave();
      }}
    >
      <label htmlFor="meeting-name" className="text-meta text-ink-2">
        Meeting name
      </label>
      <input
        id="meeting-name"
        autoFocus
        value={naming}
        maxLength={120}
        disabled={busy}
        autoComplete="off"
        onChange={(event) => onNaming(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape" && !busy) onNaming(null);
        }}
        className="w-full rounded-inset bg-paper-2 px-3 py-2 text-body shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
      />
      <div className="flex flex-wrap gap-2">
        <Button
          keepWidth
          type="submit"
          variant="primary"
          size="sm"
          disabled={busy || !naming.trim()}
        >
          {busy ? "Saving…" : "Save name"}
        </Button>
        <Button size="sm" disabled={busy} onClick={() => onNaming(null)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
