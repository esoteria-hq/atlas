// Explicit Record Audio and Stop on a meeting page and Record a meeting on the Calendar, following
// main's real capture state; a recording the microphone kept from starting offers its settings.
// The website records nothing: it says the Atlas app on the rep's computer does.
import { cn } from "../../lib/utils";
import { useEffect, useState } from "react";
import type { MeetingCaptureState } from "../../../contract/generated";
import { NeedsTheApp } from "../../components/needs-the-app";
import { toast } from "../../components/toast";
import { computerWord, onTheWeb } from "../../lib/platform";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

/** Starts or stops the recording, then reads where it is. */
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
  /** R98: the meeting page's one key at its head's right: `Record audio`, or while recording the
   * one vermilion dot and Stop; no "Not recording" beside it. */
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
      // A problem main kept is said under the key already; a toast would say it twice.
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
  // Capture in one line (round 5): a vermilion dot while it records (vermilion is recording's
  // alone), else "Not recording" beside the key, so a live call always says whether Atlas hears it.
  // The Calendar's key says only what is going on (old Atlas: "Recording on this Mac.").
  const calendarLine =
    meetingId === null && state.state !== "idle"
      ? state.state === "recording"
        ? `Recording on this ${computerWord()}.`
        : state.state === "starting"
          ? "Starting to record…"
          : "Saving the recording. The transcript follows from it."
      : null;
  const problems = (
    <>
      {state.problem && (
        <p role="status" className="m-0 text-meta text-ink-3">
          {state.problem}
        </p>
      )}
      {state.needs_mic && (
        <Button
          size="sm"
          variant="ghost"
          className="self-start"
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
          {recording && (
            <span
              role="img"
              aria-label="Recording both sides of the call"
              data-recording-dot=""
              className="size-2 flex-none rounded-full bg-[var(--color-rec)]"
            />
          )}
          <Button
            size="sm"
            variant="ghost"
            aria-label={recording ? "Stop recording" : undefined}
            disabled={busy || (state.state !== "idle" && !recording)}
            onClick={() => void act()}
          >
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
  return (
    <div className="flex flex-col gap-1.5">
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
              active && state.state === "recording" ? "font-medium text-ink" : "text-ink-2",
            )}
          >
            {active
              ? state.state === "recording"
                ? "Recording both sides of the call."
                : "Saving your meeting audio."
              : "Not recording"}
          </span>
        )}
        {/* R65: a ghost text key, no ringed pill. */}
        <Button
          size="sm"
          variant="ghost"
          disabled={busy || (state.state !== "idle" && (!active || state.state !== "recording"))}
          onClick={() => void act()}
        >
          {active
            ? state.state === "recording"
              ? "Stop recording"
              : state.state === "starting"
                ? "Starting recording"
                : "Saving recording"
            : meetingId === null
              ? "Record a meeting"
              : "Record audio"}
        </Button>
      </div>
      {problems}
    </div>
  );
}
