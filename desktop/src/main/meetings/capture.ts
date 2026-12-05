// Each meeting owns a native recorder process, separate from the hotkey helper and short takes.
// Why it couldn't start is said in the rep's words; the recorder's own lines go to the log only.
import { stopRecorder } from "./stop-recorder";
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { cannotRun } from "../helper/client";
import { helperEnvironment } from "../helper/unpacking";
import { micNeeded } from "../../shared/meeting-words";

export interface CaptureMeter {
  micSilent: boolean;
  totalMs: number;
  stalledMs: number;
  captureLossMs: number;
}
/** Native capture warnings and shutdown escalation, shown in the user's words. */
export type CaptureWarning = "mic_silent" | "capture_stalled" | "stop_forced";
export interface NativeTake {
  ended: Promise<number>;
  /** Idempotent, at most 20 seconds; escalation is interrupted even if the child exits zero. */
  stop(): ReturnType<typeof stopRecorder>;
  meter: CaptureMeter;
  onWarning(listener: (warning: CaptureWarning) => void): void;
}

const MISSING =
  "Atlas's recorder is missing from this computer. Reinstall Atlas to record meetings.";
const NOT_STARTED = "Atlas couldn't start recording. Try again, or restart Atlas.";
const NOT_READY = "The recorder didn't start in time. Try again, or restart Atlas.";

/** The recorder's start failures (native/mac MeetingRecorder.swift, MeetingCommands.swift), in
 * the rep's words; anything else is NOT_STARTED. */
const STARTS: readonly (readonly [RegExp, string])[] = [
  [
    /requires macOS 14\.2/,
    "Recording meetings needs macOS 14.2 or later. Update this Mac to record.",
  ],
  [
    /could not tap system audio/,
    "Atlas can't hear this Mac's audio. Allow Atlas under Microphone and Audio Recording in System Settings → Privacy & Security, then try again.",
  ],
  [
    /no audio devices available/,
    "Atlas found no microphone or speaker to record from. Connect one, then try again.",
  ],
  [
    /failed to open the output file/,
    "Atlas couldn't save audio on this computer. Free up some space, then try again.",
  ],
];

/** Why the recorder didn't start, for the rep, from what it wrote on its way out. */
/** The microphone kept the recorder (or the check before it) from starting: the controller opens
 * its settings and the Record key offers them. */
export class MicrophoneBlocked extends Error {
  constructor() {
    super(micNeeded(process.platform));
  }
}

/** The recorder's line when the microphone kept it from starting. */
const MIC_BLOCKED = /could not start audio capture/;

export function startFailure(stderr: string): string {
  return STARTS.find(([line]) => line.test(stderr))?.[1] ?? NOT_STARTED;
}

interface CaptureOptions {
  binary: string;
  path: string;
  microphones?: readonly (string | null)[];
}

export async function captureMeeting({
  binary,
  path,
  microphones,
}: CaptureOptions): Promise<NativeTake> {
  const child = spawn(
    binary,
    ["record", path, ...(microphones ? ["--microphones", JSON.stringify(microphones)] : [])],
    { stdio: ["pipe", "pipe", "pipe"], windowsHide: true, env: helperEnvironment() },
  );
  // An already exited recorder can close its stop pipe before Node writes to it.
  child.stdin.on("error", () => undefined);
  const meter: CaptureMeter = { micSilent: false, totalMs: 0, stalledMs: 0, captureLossMs: 0 };
  const listeners: ((warning: CaptureWarning) => void)[] = [];
  const warn = (warning: CaptureWarning) => {
    for (const listener of listeners) listener(warning);
  };
  let stderr = "";
  child.stderr.on("data", (bytes: Buffer) => {
    stderr = (stderr + bytes.toString()).slice(-2000);
  });
  let ready = false;
  let resolveReady: () => void = () => undefined;
  let rejectReady: (error: Error) => void = () => undefined;
  const started = new Promise<void>((resolve, reject) => {
    resolveReady = resolve;
    rejectReady = reject;
  });
  const lines = createInterface({ input: child.stdout });
  lines.on("line", (line) => {
    if (line === "ready") {
      ready = true;
      resolveReady();
    }
    if (line === "warning mic_silent") {
      // Said once a take: the recorder may say it again as the take goes on.
      if (!meter.micSilent) warn("mic_silent");
      meter.micSilent = true;
    }
    if (line === "warning capture_stalled") warn("capture_stalled");
    for (const [, key, value] of line.matchAll(/(total_ms|stalled_ms|capture_loss_ms)=(\d+)/g)) {
      const number = Number(value);
      if (key === "total_ms") meter.totalMs = number;
      else if (key === "stalled_ms") meter.stalledMs = number;
      else meter.captureLossMs = number;
    }
    const elapsed = Number(/elapsed_ms=(\d+)/.exec(line)?.[1] ?? 0);
    if (elapsed) meter.captureLossMs = Math.max(0, elapsed - meter.totalMs) + meter.stalledMs;
  });
  const ended = new Promise<number>((resolve) => {
    child.once("error", (error) => {
      // The recorder couldn't run at all: said for the rep, not as the system's spawn error.
      rejectReady(new Error(cannotRun(error) ? MISSING : NOT_STARTED));
      resolve(2);
    });
    child.once("close", (code) => {
      clearTimeout(timer);
      lines.close();
      if (!ready) {
        console.warn(`Atlas: the meeting recorder didn't start (exit ${code}): ${stderr.trim()}`);
        rejectReady(
          MIC_BLOCKED.test(stderr) ? new MicrophoneBlocked() : new Error(startFailure(stderr)),
        );
      }
      resolve(code ?? 1);
    });
  });
  const timer = setTimeout(() => {
    console.warn(`Atlas: the meeting recorder wasn't ready in 15 s: ${stderr.trim()}`);
    rejectReady(new Error(NOT_READY));
  }, 15_000);
  let stopping: ReturnType<typeof stopRecorder> | null = null;
  const stop = () =>
    (stopping ??= stopRecorder({
      child,
      ended,
      escalated: () => warn("stop_forced"),
    }));
  try {
    await started;
  } catch (error) {
    await stop().catch((failure: unknown) =>
      console.warn("Atlas: recorder cleanup failed", failure),
    );
    throw error;
  } finally {
    clearTimeout(timer);
  }
  return {
    ended,
    meter,
    onWarning: (listener) => {
      listeners.push(listener);
    },
    stop,
  };
}
