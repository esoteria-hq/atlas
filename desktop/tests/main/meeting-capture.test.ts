// Starting a meeting's recorder: what the rep reads when it can't start, and what it warns of while
// it records. Each recorder here is a small script standing in for the native one.
import { chmodSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it, vi } from "vitest";
import {
  type CaptureWarning,
  MicrophoneBlocked,
  captureMeeting,
  startFailure,
} from "../../src/main/meetings/capture";
import { micNeeded } from "../../src/shared/meeting-words";

/** What a recording refused for the microphone says, on this computer. */
const MIC = micNeeded(process.platform);

/** Whether a stand-in recorder can start here: Windows starts no shell script as a program. */
const STANDS_IN = process.platform !== "win32";

/** A recorder that runs `body` as a shell script. */
function recorder(body: string): { binary: string; take: string } {
  const folder = mkdtempSync(join(tmpdir(), "atlas-capture-"));
  const binary = join(folder, "atlas-helper");
  writeFileSync(binary, `#!/bin/sh\n${body}\n`);
  chmodSync(binary, 0o755);
  return { binary, take: join(folder, "take.m4a") };
}

it("a recorder missing from this computer is said in words, never as the system's error", async () => {
  const folder = mkdtempSync(join(tmpdir(), "atlas-capture-"));
  const failed = captureMeeting({
    binary: join(folder, "atlas-helper"),
    path: join(folder, "take.wav"),
  });

  await expect(failed).rejects.toThrow(
    "Atlas's recorder is missing from this computer. Reinstall Atlas to record meetings.",
  );
  await expect(failed).rejects.not.toThrow(/ENOENT|spawn/);
});

it.runIf(STANDS_IN)(
  "a recorder macOS kept from the microphone says what to allow, and keeps its own lines out",
  async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const { binary, take } = recorder(
      'echo "record: aggregate inputs [1, 2] at 48000.0 Hz" >&2\n' +
        'echo "record: could not start audio capture (status 560492391) — grant Microphone in System Settings > Privacy & Security" >&2\n' +
        "exit 2",
    );

    const failed = captureMeeting({ binary, path: take });

    await expect(failed).rejects.toThrow(MIC);
    await expect(failed).rejects.toBeInstanceOf(MicrophoneBlocked);
    await expect(failed).rejects.not.toThrow(/aggregate|status/);
  },
);

it("each known start failure has its own words; anything else one plain sentence", () => {
  expect(startFailure("record requires macOS 14.2+")).toBe(
    "Recording meetings needs macOS 14.2 or later. Update this Mac to record.",
  );
  expect(startFailure("record: could not tap system audio (status -1)")).toMatch(
    /^Atlas can't hear this Mac's audio\. Allow Atlas under Microphone and Audio Recording/,
  );
  expect(startFailure("record: no audio devices available for capture")).toBe(
    "Atlas found no microphone or speaker to record from. Connect one, then try again.",
  );
  expect(startFailure("record: failed to open the output file: disk full")).toBe(
    "Atlas couldn't save audio on this computer. Free up some space, then try again.",
  );
  expect(startFailure("record: aggregate inputs [1] at 16000 Hz\nsomething new")).toBe(
    "Atlas couldn't start recording. Try again, or restart Atlas.",
  );
});

it.runIf(STANDS_IN)(
  "warns once of a silent microphone, and of every stall, while it records",
  async () => {
    const { binary, take } = recorder(
      "echo ready\nsleep 0.2\necho 'warning mic_silent'\necho 'warning mic_silent'\n" +
        "echo 'warning capture_stalled'\nread line\nexit 0",
    );
    const native = await captureMeeting({ binary, path: take });
    const heard: CaptureWarning[] = [];
    native.onWarning((warning) => heard.push(warning));

    await vi.waitFor(() => expect(heard).toEqual(["mic_silent", "capture_stalled"]));
    expect(native.meter.micSilent).toBe(true);
    await expect(native.stop()).resolves.toBe(0);
  },
);

it.runIf(STANDS_IN)(
  "bounds a recorder that ignores Stop and termination while retaining its audio",
  async () => {
    const { binary, take } = recorder(
      'echo $$ > "$2.pid"\ntrap "" TERM\nprintf saved > "$2"\necho ready\n' +
        "while read line; do :; done\nwhile :; do sleep 0.05; done",
    );
    const native = await captureMeeting({ binary, path: take });
    const pid = Number(readFileSync(`${take}.pid`, "utf8"));
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      let code: number | "forced" | undefined;
      const stopping = native.stop().then((result) => {
        code = result;
      });
      expect(native.stop()).toBe(native.stop());
      await vi.advanceTimersByTimeAsync(15_000);
      await vi.advanceTimersByTimeAsync(3_000);
      await vi.waitFor(() => expect(code).toBeDefined(), { timeout: 1_000 });
      await stopping;
      expect(code).toBe("forced");
      await expect(native.ended).resolves.not.toBe(0);
      expect(readFileSync(take, "utf8")).toBe("saved");
      expect(() => process.kill(pid, 0)).toThrow();
    } finally {
      try {
        process.kill(pid, "SIGKILL");
      } catch {
        /* The recorder has already stopped. */
      }
      vi.useRealTimers();
    }
  },
);

it.runIf(STANDS_IN)(
  "bounds inherited open pipes after the recorder exits and reports escalation honestly",
  async () => {
    // A shell, not a Node script: a second Node's start can eat the test's five seconds under load.
    // The background `sleep` is the descendant holding the recorder's output open.
    const { binary, take } = recorder(
      'sleep 600 &\necho "$$ $!" > "$2.pids"\nprintf saved > "$2"\ntrap "exit 0" TERM\n' +
        "echo ready\nwhile :; do sleep 0.05; done",
    );
    const native = await captureMeeting({ binary, path: take });
    const [pid, holder] = readFileSync(`${take}.pids`, "utf8").split(" ").map(Number);
    if (pid === undefined || holder === undefined) throw new Error("Missing test recorder IDs");
    const warnings: CaptureWarning[] = [];
    native.onWarning((warning) => warnings.push(warning));
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const stopping = native.stop();
      await vi.advanceTimersByTimeAsync(15_000);
      await vi.waitFor(() => expect(() => process.kill(pid, 0)).toThrow());
      await vi.advanceTimersByTimeAsync(5_000);
      await expect(stopping).resolves.toBe("forced");
      await expect(native.ended).resolves.toBe(0);
      expect(warnings).toEqual(["stop_forced"]);
      expect(readFileSync(take, "utf8")).toBe("saved");
    } finally {
      for (const owned of [pid, holder]) {
        try {
          process.kill(owned, "SIGKILL");
        } catch {
          /* Already stopped. */
        }
      }
      vi.useRealTimers();
    }
  },
);

it.runIf(STANDS_IN)("bounds cleanup of a recorder that never becomes ready", async () => {
  const { binary, take } = recorder(
    'echo $$ > "$2.pid"\ntrap "" TERM\nwhile read line; do :; done\nwhile :; do sleep 0.05; done',
  );
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  let pid: number | undefined;
  let failure: unknown;
  const starting = captureMeeting({ binary, path: take }).catch((error: unknown) => {
    failure = error;
  });
  try {
    // The shell makes the file before it writes the ID into it: wait for the whole line.
    const running = await vi.waitFor(() => {
      const line = /^(\d+)\n$/.exec(readFileSync(`${take}.pid`, "utf8"));
      if (!line) throw new Error("The recorder hasn't written its ID yet");
      return Number(line[1]);
    });
    pid = running;
    await vi.advanceTimersByTimeAsync(30_000);
    await vi.advanceTimersByTimeAsync(3_000);
    await vi.waitFor(() => expect(failure).toBeInstanceOf(Error));
    await starting;
    expect(failure).toMatchObject({
      message: "The recorder didn't start in time. Try again, or restart Atlas.",
    });
    expect(() => process.kill(running, 0)).toThrow();
  } finally {
    if (pid) {
      try {
        process.kill(pid, "SIGKILL");
      } catch {
        /* Already stopped. */
      }
    }
    vi.useRealTimers();
  }
});

it.runIf(STANDS_IN)(
  "passes one snapshot of the configured microphone order to the recorder",
  async () => {
    const { binary, take } = recorder(
      'printf \'%s\\n\' "$@" > "$2.args"\necho ready\nread line\nexit 0',
    );
    const microphones = ["USB microphone (front)", null];
    const native = await captureMeeting({ binary, path: take, microphones });
    try {
      expect(readFileSync(`${take}.args`, "utf8").trim().split("\n")).toEqual([
        "record",
        take,
        "--microphones",
        JSON.stringify(microphones),
      ]);
      microphones.reverse();
      expect(readFileSync(`${take}.args`, "utf8")).toContain('["USB microphone (front)",null]');
    } finally {
      await native.stop();
    }
  },
);
