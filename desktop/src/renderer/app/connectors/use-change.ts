// A change on this computer or the engine that resolves with what it changed, and why it didn't go.
import { useState } from "react";
import { attempt } from "../../lib/attempt";

export function useChange(failed: string) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const run = async <T>(asking: () => Promise<T>, after: (result: T) => void) => {
    setBusy(true);
    setProblem(null);
    const changed = await attempt(asking());
    if (changed.ok) after(changed.value);
    else setProblem(failed);
    setBusy(false);
  };
  return { busy, problem, run };
}
