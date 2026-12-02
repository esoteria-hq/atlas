// Bounded shutdown of an owned recorder; escalation never reports a clean recording.
import type { ChildProcessWithoutNullStreams } from "node:child_process";

/** Exit is still unconfirmed after forced termination; keep the journal for recovery. */
export class RecorderStopUnconfirmed extends Error {
  constructor() {
    super(
      "Atlas couldn't confirm the recorder stopped. Any audio files already written are kept on this computer for recovery.",
    );
  }
}

function within({
  ended,
  milliseconds,
}: {
  ended: Promise<number>;
  milliseconds: number;
}): Promise<number | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), milliseconds);
    void ended.then((code) => {
      clearTimeout(timer);
      resolve(code);
    });
  });
}

/** Stop, terminate, then kill; leave the audio untouched for the outbox to recover. */
export async function stopRecorder({
  child,
  ended,
  escalated,
}: {
  child: ChildProcessWithoutNullStreams;
  ended: Promise<number>;
  escalated(): void;
}): Promise<number | "forced"> {
  if (!child.stdin.destroyed) child.stdin.end("stop\n");
  const code = await within({ ended, milliseconds: 15_000 });
  if (code !== null) return code;
  escalated();
  child.kill("SIGTERM");
  if ((await within({ ended, milliseconds: 3_000 })) !== null) return "forced";
  child.kill("SIGKILL");
  if ((await within({ ended, milliseconds: 2_000 })) !== null) return "forced";
  if (child.exitCode !== null || child.signalCode !== null) {
    // Descendants can hold inherited pipes open after the recorder itself has exited.
    child.stdin.destroy();
    child.stdout.destroy();
    child.stderr.destroy();
    return "forced";
  }
  throw new RecorderStopUnconfirmed();
}
