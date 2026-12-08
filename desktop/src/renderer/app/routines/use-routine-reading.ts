// Read each routine sentence and template against current Profile sources; late replies stay tied to their words.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { RoutineReading } from "../../api/routines";
import { useSources } from "../../api/sources";
import { useOutOfReach } from "../../store/reach";
import { after } from "../../lib/timers";

const PAUSE_MS = 700;

type Preview = { sentence: string; reading: RoutineReading };
type Result = ({ kind: "reading" } & Preview) | { kind: "error"; sentence: string; error: string };
type ReadingState = Result | { kind: "empty" } | { kind: "loading" } | { kind: "unread" };

function reusablePreview({ trigger, scheduleSaid, problem }: RoutineReading): boolean {
  return (
    !!trigger &&
    !!scheduleSaid &&
    !problem &&
    (trigger.kind !== "once" || trigger.at > Date.now() / 1000)
  );
}

/**
 * The sentence as Atlas reads it once the user pauses, and once Atlas is reached again when it
 * isn't; with `routineId`, as a change to that routine. A suggestion waits for a request and
 * can show its original reading or a matching preview from this window.
 */
export function useRoutineReading({
  sentence,
  routineId,
  suggestion,
}: {
  sentence: string;
  routineId?: string;
  suggestion?: { profile: string; id: string; original: Preview | null };
}) {
  const { readRoutine } = useSources();
  const out = useOutOfReach();
  const queries = useQueryClient();
  const [key] = useState(() =>
    suggestion ? ["routine-suggestion-preview", suggestion.profile, suggestion.id] : null,
  );
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result | null>(() => {
    const cached = key ? queries.getQueryData<Preview>(key) : undefined;
    return cached?.sentence === sentence && reusablePreview(cached.reading)
      ? { kind: "reading", ...cached }
      : null;
  });
  const original = suggestion?.original;
  const isKnown = original?.sentence === sentence;
  const matching = result?.sentence === sentence ? result : null;
  const requested = !key || attempt > 0;
  const shouldRead = !!sentence && requested && !isKnown && (!key || !matching);
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- reads the sentence only once typing pauses, a wait this effect owns
  useEffect(() => {
    if (out || !shouldRead) return;
    let current = true;
    const wait = after(PAUSE_MS, () => {
      readRoutine(sentence, routineId).then(
        (reading) => {
          if (!current) return;
          const preview = { sentence, reading };
          if (key && reusablePreview(reading)) queries.setQueryData(key, preview);
          setResult({ kind: "reading", ...preview });
        },
        () =>
          current &&
          setResult({
            kind: "error",
            sentence,
            error: "Atlas couldn't read that routine. Try again.",
          }),
      );
    });
    return () => {
      current = false;
      wait();
    };
  }, [sentence, routineId, out, readRoutine, attempt, shouldRead, key, queries]);
  const state: ReadingState = isKnown
    ? { kind: "reading", ...original }
    : (matching ?? { kind: !sentence ? "empty" : requested ? "loading" : "unread" });
  return {
    ...state,
    requestRead: () => {
      if (key) queries.removeQueries({ queryKey: key, exact: true });
      setResult(null);
      setAttempt((n) => n + 1);
    },
  };
}
