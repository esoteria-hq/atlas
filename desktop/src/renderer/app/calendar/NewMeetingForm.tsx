// The user's invite form, written to the selected account's primary calendar.
import { type FormEvent, useRef, useState, useId } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useMeetingsApi } from "../../api/live-meetings";
import { Modal } from "../../components/modal";
import { FIELD_GROUP, FIELD_LOOK } from "../../components/ui/field";
import { Button } from "../../components/ui/button";
import { DateField } from "../../components/ui/date-field";
import { TimeField } from "../../components/ui/time-field";
import { dayKeyOf } from "../../lib/time";
import { minutesOf, timeAt } from "../../lib/time-typed";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import type { CalendarAccount } from "../../../contract/generated";

function localTime(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
function dayAfter(key: string): string {
  const [y = 1970, m = 1, d = 1] = key.split("-").map(Number);
  return dayKeyOf(new Date(y, m - 1, d + 1));
}
export function firstStart(day: Date, now: Date): Date {
  const first = new Date(day);
  first.setHours(9, 0, 0, 0);
  if (first > now || day.toDateString() !== now.toDateString()) return first;
  const next = new Date(now);
  next.setMinutes(now.getMinutes() < 30 ? 30 : 60, 0, 0);
  return next;
}
interface When {
  day: string;
  from: string;
  to: string;
  /** The day it ends on, once the user has said it is another one. */
  last: string | null;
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
  const [when, setWhen] = useState<When>(() => {
    const from = localTime(first).slice(11);
    return { day: dayKeyOf(first), from, to: timeAt(minutesOf(from) + 30), last: null };
  });
  // An end at or before the start is the next day's: a call can run past midnight.
  const overnight = when.last === null && minutesOf(when.to) < minutesOf(when.from);
  const start = `${when.day}T${when.from}`;
  const end = `${when.last ?? (overnight ? dayAfter(when.day) : when.day)}T${when.to}`;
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
    if (to <= from) {
      setProblem("Choose an end after the start.");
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
  return { when, setWhen, overnight, problem, busy, clashes, submit };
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
  const { when, setWhen, overnight, problem, busy, clashes, submit } = useNewMeeting(props);
  const form = useId();
  const input = `${FIELD_LOOK} w-full px-3 py-[7px] text-body`;
  return (
    <Modal
      title="New meeting"
      sub={
        <span className="text-meta text-ink-3">
          {account
            ? `On ${account.address}'s calendar, in ${zoneName()}.`
            : "Connect a calendar to create a meeting."}
        </span>
      }
      onClose={onClose}
      foot={
        <>
          <p className="m-0 min-w-[200px] flex-1 text-meta text-ink-3">
            Creating the meeting sends invitations to its guests.
          </p>
          <Button type="button" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button keepWidth type="submit" form={form} variant="primary" disabled={busy || !account}>
            {busy ? "Creating meeting" : clashes.length ? "Create anyway" : "Create meeting"}
          </Button>
        </>
      }
    >
      <form
        id={form}
        aria-label="New meeting"
        onSubmit={(event) => void submit(event)}
        className="flex flex-none flex-col gap-4"
      >
        <label className={FIELD_GROUP}>
          Title
          <input name="title" required maxLength={300} className={input} />
        </label>
        <div className="grid grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)] gap-3">
          <div className={FIELD_GROUP}>
            <span aria-hidden="true">Day</span>
            <DateField
              aria-label="Day"
              value={when.day}
              onChange={(day) =>
                setWhen({
                  ...when,
                  day,
                  last: when.last !== null && when.last < day ? day : when.last,
                })
              }
              className="w-full"
            />
          </div>
          <div className={FIELD_GROUP}>
            <label htmlFor={`${form}-starts`}>Starts</label>
            <TimeField
              id={`${form}-starts`}
              value={when.from}
              // The meeting keeps its length as its start moves.
              onChange={(from) => {
                const long = minutesOf(when.to) - minutesOf(when.from);
                setWhen({ ...when, from, to: timeAt(minutesOf(from) + long) });
              }}
              className="w-full"
            />
          </div>
          <div className={FIELD_GROUP}>
            <label htmlFor={`${form}-ends`}>
              Ends{overnight && <span className="font-normal text-ink-3"> next day</span>}
            </label>
            <TimeField
              id={`${form}-ends`}
              value={when.to}
              after={when.last === null || when.last === when.day ? when.from : undefined}
              onChange={(to) => setWhen({ ...when, to })}
              className="w-full"
            />
          </div>
        </div>
        {when.last === null ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="-mt-2.5 -ml-3 self-start"
            onClick={() => setWhen({ ...when, last: overnight ? dayAfter(when.day) : when.day })}
          >
            Ends another day
          </Button>
        ) : (
          <div className="flex items-end gap-3">
            <div className={FIELD_GROUP}>
              <span aria-hidden="true">Last day</span>
              <DateField
                aria-label="Last day"
                min={when.day}
                value={when.last}
                onChange={(last) => setWhen({ ...when, last })}
                className="w-[180px]"
              />
            </div>
            <Button type="button" variant="ghost" onClick={() => setWhen({ ...when, last: null })}>
              One day only
            </Button>
          </div>
        )}
        <div className="grid grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] gap-3">
          <label className={FIELD_GROUP}>
            Guests
            <input name="guests" placeholder="Emails, separated by commas" className={input} />
          </label>
          <label className={FIELD_GROUP}>
            Location
            <input name="location" className={input} />
          </label>
        </div>
        <label className={FIELD_GROUP}>
          Agenda
          <textarea data-raw="field" name="agenda" rows={2} className={input} />
        </label>
        <label className="flex items-center gap-2.5 text-body text-ink">
          <input type="checkbox" name="conference" defaultChecked className="size-4 flex-none" />
          <span>
            Add a {account?.provider === "microsoft" ? "Microsoft Teams" : "Google Meet"} link
          </span>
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
      </form>
    </Modal>
  );
}
