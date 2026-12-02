// A change on this computer or the engine that resolves with what it changed: the panel waits on
// it and says, in `failed`'s words, if it didn't go. Shared by the Manage panels of the Mac apps
// and of what else Atlas reaches without a sign-in (`LocalManage`).
import { useState } from "react";
import { attempt } from "../../lib/attempt";

async function askThen<T>(asking: () => Promise<T>, after: (result: T) => void): Promise<void> {
  after(await asking());
}

export function useChange(failed: string) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const run = async <T>(asking: () => Promise<T>, after: (result: T) => void) => {
    setBusy(true);
    setProblem(null);
    const changed = await attempt(askThen(asking, after));
    if (!changed.ok) setProblem(failed);
    setBusy(false);
  };
  return { busy, problem, run };
}
