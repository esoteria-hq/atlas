// What a card asks the engine for when the rep presses one of its keys: busy while it goes, and why
// not in the engine's words (or the card's own, `failed`) when it didn't.
import { useState } from "react";
import { attempt } from "../../lib/attempt";

export function useCardRequest() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  /** Runs `go`, true once it went; a throw is the problem the card says. */
  async function request(go: () => Promise<unknown>, failed: string): Promise<boolean> {
    setBusy(true);
    setProblem(null);
    const went = await attempt(go());
    if (!went.ok) setProblem(went.error instanceof Error ? went.error.message : failed);
    setBusy(false);
    return went.ok;
  }
  return { busy, problem, request };
}
