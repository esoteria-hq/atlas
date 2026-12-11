// The user's invite form, written to the selected account's primary calendar.
import { type FormEvent, useId, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useMeetingsApi } from "../../api/live-meetings";
import { OpenLayer } from "../../components/open-layer";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import type { CalendarAccount } from "../../../contract/generated";

function localTime(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
export function firstStart(day: Date, now: Date): Date {
  const first = new Date(day);
  first.setHours(9, 0, 0, 0);
  if (first > now || day.toDateString() !== now.toDateString()) return first;
  const next = new Date(now);
  next.setMinutes(now.getMinutes() < 30 ? 30 : 60, 0, 0);
  return next;
}
interface NewMeetingProps {
  day: Date;
  account: CalendarAccount | undefined;
  onClose: () => void;
}
function useNewMeeting({ day, account, onClose }: NewMeetingProps) {
  const meetingsApi = useMeetingsApi();
  const navigator = useNavigator();
  const queries = useQueryClient();
  const [first] = useState(() => firstStart(day, new Date()));
  const [start, setStart] = useState(localTime(first));
  const [end, setEnd] = useState(localTime(new Date(first.getTime() + 30 * 60_000)));
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const submission = useRef({ signature: "", id: "" });
  const [clashes, setClashes] = useState<string[]>([]);
  const [checked, setChecked] = useState("");
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!meetingsApi.createMeeting || submitting.current) return;
    const fields = new FormData(event.currentTarget);
    const from = new Date(start),
      to = new Date(end);
    if (!Number.isFinite(from.getTime()) || !Number.isFinite(to.getTime()) || to <= from) {
      setProblem("Choose an end time after the start.");
      return;
    }
    // A nonexistent DST wall time must not silently shift the invitation.
    if (localTime(from) !== start || localTime(to) !== end) {
      setProblem("That time doesn't exist on your clock. Choose another time.");
      return;
    }
    submitting.current = true;
    setBusy(true);
    setProblem("");
    const done = () => {
      submitting.current = false;
      setBusy(false);
    };
    const failed = (error: unknown) => {
      setProblem(error instanceof Error ? error.message : "Atlas couldn't create this meeting.");
      done();
    };
    const read = await attempt(meetingsApi.meetings(from.getTime(), to.getTime()));
    if (!read.ok) return failed(read.error);
    const overlaps =
      read.value?.meetings.filter(
        (m) =>
          !m.allDay && Date.parse(m.start) < to.getTime() && Date.parse(m.end) > from.getTime(),
      ) ?? [];
    const fingerprint = `${start}:${end}:${overlaps.map((m) => `${m.id}:${m.start}:${m.end}`).join(",")}`;
    if (overlaps.length && checked !== fingerprint) {
      setClashes(overlaps.map((m) => m.title || "Untitled meeting"));
      setChecked(fingerprint);
      done();
      return;
    }
    const invite = {
      title: String(fields.get("title") ?? "").trim(),
      start: from.toISOString(),
      end: to.toISOString(),
      ...(account?.id !== undefined ? { connection_id: account.id } : {}),
      attendees: String(fields.get("guests") ?? "")
        .split(/[;,\n]/)
        .map((v) => v.trim())
        .filter(Boolean),
      agenda: String(fields.get("agenda") ?? ""),
      location: String(fields.get("location") ?? ""),
      conference: fields.get("conference") === "on",
    };
    const signature = JSON.stringify(invite);
    if (submission.current.signature !== signature)
      submission.current = { signature, id: crypto.randomUUID() };
    const made = await attempt(
      meetingsApi.createMeeting({ ...invite, request_id: submission.current.id }),
    );
    if (!made.ok) return failed(made.error);
    const reread = await attempt(queries.invalidateQueries({ queryKey: ["meetings"] }));
    if (!reread.ok) return failed(reread.error);
    onClose();
    if (made.value) navigator.go("meeting", { id: made.value });
    done();
  };
  return { start, end, setStart, setEnd, problem, busy, clashes, submit };
}
/** The zone's name, not its IANA id alone: an alias ("Asia/Calcutta") reads as another place. */
function zoneName(): string {
  return (
    new Intl.DateTimeFormat("en-US", { timeZoneName: "long" })
      .formatToParts(new Date())
      .find((part) => part.type === "timeZoneName")?.value ??
    Intl.DateTimeFormat().resolvedOptions().timeZone
  );
}

export function NewMeetingForm(props: NewMeetingProps) {
  const { account, onClose } = props;
  const { start, end, setStart, setEnd, problem, busy, clashes, submit } = useNewMeeting(props);
  const [titleMissing, setTitleMissing] = useState(false);
  const titleProblemId = useId();
  const input = "rounded-paper border border-hair-2 bg-paper px-3 py-2 text-ink";
  return (
    <OpenLayer onClose={onClose}>
      <form
        aria-label="New meeting"
        onSubmit={(event) => void submit(event)}
        className="mb-5 flex flex-col gap-3 rounded-paper border border-hair-2 p-4"
      >
        <p className="m-0 text-ink-3">
          {account
            ? `Create on ${account.address}'s calendar. Times are in ${zoneName()}.`
            : "Connect a calendar to create a meeting."}
        </p>
        <p id={titleProblemId} role="alert" className={titleMissing ? "m-0 text-ink" : "sr-only"}>
          {titleMissing ? "Enter a meeting title." : null}
        </p>
        <label className="flex flex-col gap-1">
          Title
          <input
            name="title"
            required
            maxLength={300}
            className={input}
            aria-invalid={titleMissing || undefined}
            aria-describedby={titleMissing ? titleProblemId : undefined}
            onInvalid={() => setTitleMissing(true)}
            onChange={() => setTitleMissing(false)}
          />
        </label>
        <div className="flex flex-wrap gap-3">
          <label className="flex flex-col gap-1">
            Starts
            <input
              type="datetime-local"
              required
              value={start}
              onChange={(e) => setStart(e.target.value)}
              className={input}
            />
          </label>
          <label className="flex flex-col gap-1">
            Ends
            <input
              type="datetime-local"
              required
              value={end}
              onChange={(e) => setEnd(e.target.value)}
              className={input}
            />
          </label>
        </div>
        <label className="flex flex-col gap-1">
          Guests
          <input
            name="guests"
            placeholder="Email addresses, separated by commas"
            className={input}
          />
        </label>
        <label className="flex flex-col gap-1">
          Location
          <input name="location" className={input} />
        </label>
        <label className="flex flex-col gap-1">
          Agenda
          <textarea data-raw="field" name="agenda" rows={3} className={input} />
        </label>
        <label>
          <input type="checkbox" name="conference" defaultChecked /> Add a{" "}
          {account?.provider === "microsoft" ? "Microsoft Teams" : "Google Meet"} link
        </label>
        {!!clashes.length && (
          <p role="status" className="m-0">
            This overlaps {clashes.join(", ")}. Create it anyway to keep both meetings.
          </p>
        )}
        {problem && (
          <p role="alert" className="m-0 text-ink">
            {problem}
          </p>
        )}
        <div className="flex gap-2">
          <Button keepWidth type="submit" variant="primary" disabled={busy || !account}>
            {busy ? "Creating meeting" : clashes.length ? "Create anyway" : "Create meeting"}
          </Button>
          <Button type="button" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
        </div>
        <p className="m-0 text-meta text-ink-3">
          Creating the meeting sends invitations to its guests.
        </p>
      </form>
    </OpenLayer>
  );
}
