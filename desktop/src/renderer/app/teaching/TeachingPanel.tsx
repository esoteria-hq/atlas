// Teach a task on the Screen: record the cloud computer, then Atlas learns the task in the chat.
import { answerOf } from "../../api";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { type EngineClient, reason } from "../../api";
import type { TeachingView } from "../../../contract/generated";
import { teachingKey, TEACHING_KEY, useDemonstration } from "../../api/teaching";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { every } from "../../lib/timers";

const WARN_SECONDS = 60;

export function TeachingButton({
  engine,
  sessionId,
  onStart,
}: {
  engine: EngineClient;
  sessionId?: string | null;
  onStart?: () => void;
}) {
  const teaching = useTeaching(engine, sessionId, onStart);
  const { demo, read, busy, problem, remaining, start, act } = teaching;
  if (demo?.state === "recording" || demo?.state === "captured") {
    const recording = demo.state === "recording";
    return (
      <span className="inline-flex flex-wrap items-center gap-2">
        <span
          role="status"
          className="inline-flex items-center gap-2 text-meta font-medium text-ink tabular-nums"
        >
          {recording && (
            <span aria-hidden="true" className="size-2 flex-none rounded-full bg-save" />
          )}
          {recording
            ? `Recording · ${clock(remaining)}`
            : "Recording ended · Atlas learns from it once it's free"}
          {recording && remaining <= WARN_SECONDS && " · Less than a minute left"}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <Button
            variant="quiet"
            size="sm"
            aria-label="Discard recording"
            disabled={busy}
            onClick={() =>
              void act(() => engine.once("teaching.cancel", { id: demo.id }).then(answerOf))
            }
          >
            Discard
          </Button>
          {recording && (
            <Button
              variant="primary"
              size="sm"
              aria-label="Stop recording"
              disabled={busy}
              onClick={() =>
                void act(() => engine.once("teaching.finish", { id: demo.id }).then(answerOf))
              }
            >
              Stop
            </Button>
          )}
        </span>
        {problem && <span role="alert">{problem}</span>}
      </span>
    );
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button variant="quiet" size="sm" disabled={!sessionId || busy} onClick={() => void start()}>
        Teach a task
      </Button>
      {demo?.state === "failed" && (
        <>
          {demo.detail && (
            <span role="status" className="text-meta text-ink-3">
              {demo.detail}
            </span>
          )}
          <Button
            variant="quiet"
            size="sm"
            disabled={busy}
            onClick={() =>
              void act(() => engine.once("teaching.cancel", { id: demo.id }).then(answerOf))
            }
          >
            Discard recording
          </Button>
        </>
      )}
      {problem && <span role="alert">{problem}</span>}
      {read.isError && (
        <>
          <span role="alert">The recording could not be loaded.</span>
          <Button size="sm" variant="quiet" onClick={() => void read.refetch()}>
            Try again
          </Button>
        </>
      )}
    </span>
  );
}

const clock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

function useTeaching(engine: EngineClient, sessionId?: string | null, onStart?: () => void) {
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [now, setNow] = useState(() => Date.now());
  const queryKey = teachingKey(sessionId);
  const read = useDemonstration(sessionId);
  const demo = read.data;
  useEffect(() => {
    if (demo?.state !== "recording") return;
    return every(500, () => setNow(Date.now()));
  }, [demo?.state]);
  useEffect(() => {
    if (demo?.state === "recording") onStart?.();
  }, [demo?.id, demo?.state, onStart]);
  async function act(work: () => Promise<TeachingView>) {
    setBusy(true);
    setProblem("");
    const done = await attempt(
      work().then(async (view) => {
        queries.setQueryData(queryKey, view);
        await queries.invalidateQueries({ queryKey: TEACHING_KEY });
      }),
    );
    if (!done.ok) setProblem(reason(done.error));
    setBusy(false);
  }
  const remaining = demo
    ? Math.max(
        0,
        Math.min(
          Math.round(demo.deadline - demo.started_at),
          Math.ceil(demo.deadline - now / 1000),
        ),
      )
    : 600;
  const start = () =>
    act(() =>
      engine
        .once("teaching.start", { id: crypto.randomUUID(), session_id: sessionId ?? "" })
        .then(answerOf),
    );
  return { demo, read, busy, problem, remaining, start, act };
}
