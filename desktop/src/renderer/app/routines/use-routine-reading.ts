// Read each routine sentence and template against current Profile sources; late replies stay tied to their words.
import { useEffect, useState } from "react";
import type { RoutineReading } from "../../api/routines";
import { useSources } from "../../api/sources";
import { useOutOfReach } from "../../store/reach";
import { after } from "../../lib/timers";

/** How long the rep pauses before Atlas reads what they typed. */
const PAUSE_MS = 700;

/** The sentence as Atlas reads it once the user pauses, and once Atlas is reached again when it
 * isn't; with `routineId`, as the change to that saved routine (Edit). `known` is a reading Atlas
 * already gave of its words (a suggestion's), which stands while the sentence is those words. */
export function useRoutineReading(
  sentence: string,
  routineId?: string,
  known?: { sentence: string; reading: RoutineReading } | null,
) {
  const { readRoutine } = useSources();
  const out = useOutOfReach();
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{
    sentence: string;
    reading?: RoutineReading;
    error?: string;
  } | null>(null);
  const isKnown = !!known && known.sentence === sentence;
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- reads the sentence only once typing pauses, a wait this effect owns
  useEffect(() => {
    if (!sentence || out || isKnown) return;
    let current = true;
    const wait = after(PAUSE_MS, () => {
      readRoutine(sentence, routineId).then(
        (reading) => current && setResult({ sentence, reading }),
        () =>
          current && setResult({ sentence, error: "Atlas couldn't read that routine. Try again." }),
      );
    });
    return () => {
      current = false;
      wait();
    };
  }, [sentence, routineId, out, readRoutine, attempt, isKnown]);
  const matching: typeof result = isKnown ? known : result?.sentence === sentence ? result : null;
  return {
    reading: matching?.reading ?? null,
    error: matching?.error ?? null,
    loading: !!sentence && !matching,
    retry: () => {
      setResult(null);
      setAttempt((n) => n + 1);
    },
  };
}
