// Record and Stop on a meeting page and the Calendar, following main's real capture state.
import { cn } from "../../lib/utils";
import { useEffect, useState } from "react";
import type { MeetingCaptureState } from "../../../contract/generated";
import { NeedsTheApp } from "../../components/needs-the-app";
import { toast } from "../../components/toast";
import { computerWord, onTheWeb } from "../../lib/platform";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

async function recordOrStop(active: boolean, meetingId: string | null) {
  if (active) await window.atlas.meetings.stop();
  else await window.atlas.meetings.start(meetingId);
  return window.atlas.meetings.state();
}

export function RecordingKeys({
  meetingId,
  head = false,
}: {
  meetingId: string | null;
  head?: boolean;
}) {
  if (onTheWeb())
    return <NeedsTheApp>The Atlas app on your computer records meetings.</NeedsTheApp>;
  return <RecordingOnThisComputer meetingId={meetingId} head={head} />;
}

function RecordingOnThisComputer({ meetingId, head }: { meetingId: string | null; head: boolean }) {
  const [state, setState] = useState<MeetingCaptureState>({ state: "idle" });
  const [busy, setBusy] = useState(false);
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- reads the recording's state, then follows main's event for it: one value main pushes
  useEffect(() => {
    let here = true;
    void window.atlas.meetings.state().then((state) => {
      if (here) setState(state);
    });
    const off = window.atlas.meetings.onState(setState);
    return () => {
      here = false;
      off();
    };
  }, []);
  const active = (meetingId === null || state.meeting_id === meetingId) && state.state !== "idle";
  const act = async () => {
    setBusy(true);
    const acted = await attempt(recordOrStop(active, meetingId));
    if (!acted.ok) {
      const now = await attempt(window.atlas.meetings.state());
      if (!now.ok) {
        setBusy(false);
        throw now.error;
      }
      setState(now.value);
      if (!now.value.problem)
        toast(
          acted.error instanceof Error
            ? acted.error.message
            : "Atlas couldn't record this meeting.",
        );
    } else setState(acted.value);
    setBusy(false);
  };
  const calendarLine =
    meetingId === null && state.state !== "idle"
      ? state.state === "recording"
        ? `Recording on this ${computerWord()}.`
        : state.state === "starting"
          ? "Starting to record…"
          : "Saving the recording. The transcript follows from it."
      : null;
  // On the Calendar the key stands in the page's row of keys, so what went wrong goes on a line of
  // its own under the whole row, and no key moves.
  const inRow = meetingId === null;
  const problems = (
    <>
      {state.problem && (
        <p
          role="status"
          className={cn(
            "m-0 text-meta text-ink-3",
            inRow && "order-last w-0 min-w-full text-right",
          )}
        >
          {state.problem}
        </p>
      )}
      {state.needs_mic && (
        <Button
          size="sm"
          variant="ghost"
          className={inRow ? "order-last ml-auto" : "self-start"}
          onClick={() => void window.atlas.grants.openSettings("mic")}
        >
          Open Microphone settings
        </Button>
      )}
    </>
  );
  if (head) {
    const recording = active && state.state === "recording";
    return (
      <div className="flex flex-col items-end gap-1.5">
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="quiet"
            aria-label={recording ? "Stop recording" : undefined}
            disabled={busy || (state.state !== "idle" && !recording)}
            onClick={() => void act()}
          >
            {recording ? (
              <span
                role="img"
                aria-label="Recording both sides of the call"
                data-recording-dot=""
                className="size-2 flex-none rounded-full bg-[var(--color-rec)]"
              />
            ) : (
              <Icon name="mic" size="xs" />
            )}
            {active
              ? recording
                ? "Stop"
                : state.state === "starting"
                  ? "Starting recording"
                  : "Saving recording"
              : "Record audio"}
          </Button>
        </div>
        {problems}
      </div>
    );
  }
  const recording = active && state.state === "recording";
  return (
    <div className={inRow ? "contents" : "flex flex-col gap-1.5"}>
      <div className="flex flex-wrap items-center gap-2.5">
        {calendarLine && (
          <span role="status" className="inline-flex items-center text-meta text-ink-2">
            {calendarLine}
          </span>
        )}
        {meetingId !== null && (
          <span
            role="status"
            className={cn(
              "inline-flex items-center text-meta",
              recording ? "font-medium text-ink" : "text-ink-2",
            )}
          >
            {active
              ? recording
                ? "Recording both sides of the call."
                : "Saving your meeting audio."
              : "Not recording"}
          </span>
        )}
        <Button
          size="sm"
          variant="quiet"
          disabled={busy || (state.state !== "idle" && (!active || !recording))}
          onClick={() => void act()}
        >
          {recording ? (
            <span
              aria-hidden="true"
              data-recording-dot=""
              className="size-2 flex-none rounded-full bg-[var(--color-rec)]"
            />
          ) : (
            <Icon name="mic" size="xs" />
          )}
          <span className={cn(inRow && !active && "max-[1240px]:sr-only")}>
            {active
              ? recording
                ? "Stop recording"
                : state.state === "starting"
                  ? "Starting recording"
                  : "Saving recording"
              : meetingId === null
                ? "Record a meeting"
                : "Record audio"}
          </span>
        </Button>
      </div>
      {problems}
    </div>
  );
}
