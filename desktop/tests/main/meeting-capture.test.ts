// Starting a meeting's recorder: what the rep reads when it can't start, and what it warns of while
// it records. Each recorder here is a small script standing in for the native one: a shell script
// on a Mac or Linux, a Node script run as an .exe on Windows (`windows-stand-in.ts`).
import { chmodSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { beforeAll, expect, it, vi } from "vitest";
import {
  type CaptureWarning,
  MicrophoneBlocked,
  captureMeeting,
  startFailure,
} from "../../src/main/meetings/capture";
import { micNeeded } from "../../src/shared/meeting-words";
import { standIn, standInsReady } from "./windows-stand-in";

/** What a recording refused for the microphone says, on this computer. */
const MIC = micNeeded(process.platform);

const WINDOWS = process.platform === "win32";

beforeAll(standInsReady, 120_000);

/** A recorder that runs `sh` as a shell script, or on Windows `js`, which finds the take's path in
 * `take`. */
function recorder({ sh, js }: { sh: string; js: string }): { binary: string; take: string } {
  const folder = mkdtempSync(join(tmpdir(), "atlas-capture-"));
  const take = join(folder, "take.m4a");
  if (WINDOWS) {
    const binary = join(folder, "atlas-helper.exe");
    standIn(binary, `import * as fs from "node:fs";\nconst take = process.argv[3];\n${js}\n`);
    return { binary, take };
  }
  const binary = join(folder, "atlas-helper");
  writeFileSync(binary, `#!/bin/sh\n${sh}\n`);
  chmodSync(binary, 0o755);
  return { binary, take };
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

it("a recorder macOS kept from the microphone says what to allow, and keeps its own lines out", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const { binary, take } = recorder({
    sh:
      'echo "record: aggregate inputs [1, 2] at 48000.0 Hz" >&2\n' +
      'echo "record: could not start audio capture (status 560492391) — grant Microphone in System Settings > Privacy & Security" >&2\n' +
      "exit 2",
    js:
      'process.stderr.write("record: aggregate inputs [1, 2] at 48000.0 Hz\\n");\n' +
      'process.stderr.write("record: could not start audio capture (status 560492391) — grant Microphone in System Settings > Privacy & Security\\n");\n' +
      "process.exitCode = 2;",
  });

  const failed = captureMeeting({ binary, path: take });

  await expect(failed).rejects.toThrow(MIC);
  await expect(failed).rejects.toBeInstanceOf(MicrophoneBlocked);
  await expect(failed).rejects.not.toThrow(/aggregate|status/);
});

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

it("warns once of a silent microphone, and of every stall, while it records", async () => {
  const { binary, take } = recorder({
    sh:
      "echo ready\nsleep 0.2\necho 'warning mic_silent'\necho 'warning mic_silent'\n" +
      "echo 'warning capture_stalled'\nread line\nexit 0",
    js:
      'console.log("ready");\nprocess.stdin.once("data", () => process.exit(0));\n' +
      'setTimeout(() => console.log("warning mic_silent\\nwarning mic_silent\\nwarning capture_stalled"), 200);',
  });
  const native = await captureMeeting({ binary, path: take });
  const heard: CaptureWarning[] = [];
  native.onWarning((warning) => heard.push(warning));

  await vi.waitFor(() => expect(heard).toEqual(["mic_silent", "capture_stalled"]));
  expect(native.meter.micSilent).toBe(true);
  await expect(native.stop()).resolves.toBe(0);
});

it("bounds a recorder that ignores Stop and termination while retaining its audio", async () => {
  // Windows ends a program at once when told to, so there it ignores only Stop.
  const { binary, take } = recorder({
    sh:
      'echo $$ > "$2.pid"\ntrap "" TERM\nprintf saved > "$2"\necho ready\n' +
      "while read line; do :; done\nwhile :; do sleep 0.05; done",
    js:
      'fs.writeFileSync(`${take}.pid`, `${process.pid}\\n`);\nfs.writeFileSync(take, "saved");\n' +
      'console.log("ready");\nprocess.stdin.on("data", () => undefined);\nsetInterval(() => undefined, 50);',
  });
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
});

it("bounds inherited open pipes after the recorder exits and reports escalation honestly", async () => {
  // A shell, not a Node script: a second Node's start can eat the test's five seconds under load.
  // The background `sleep` is the descendant holding the recorder's output open.
  const { binary, take } = recorder({
    sh:
      'sleep 600 &\necho "$$ $!" > "$2.pids"\nprintf saved > "$2"\ntrap "exit 0" TERM\n' +
      "echo ready\nwhile :; do sleep 0.05; done",
    js:
      'import { spawn } from "node:child_process";\n' +
      'const holder = spawn("ping", ["-n", "600", "127.0.0.1"], { stdio: ["ignore", "inherit", "inherit"] });\n' +
      'fs.writeFileSync(`${take}.pids`, `${process.pid} ${holder.pid}`);\nfs.writeFileSync(take, "saved");\n' +
      'console.log("ready");\nsetInterval(() => undefined, 50);',
  });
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
    // Windows tells Node the recorder ended a moment after it is gone: that moment passes in real
    // time before the fake clock moves on.
    for (const until = Date.now() + 200; Date.now() < until;)
      await new Promise((resolve) => setImmediate(resolve));
    await vi.advanceTimersByTimeAsync(5_000);
    await expect(stopping).resolves.toBe("forced");
    // Windows ends it at once with code 1; the shell script ends itself with 0 when told to.
    await expect(native.ended).resolves.toBe(WINDOWS ? 1 : 0);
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
});

it("bounds cleanup of a recorder that never becomes ready", async () => {
  const { binary, take } = recorder({
    sh: 'echo $$ > "$2.pid"\ntrap "" TERM\nwhile read line; do :; done\nwhile :; do sleep 0.05; done',
    js:
      "fs.writeFileSync(`${take}.pid`, `${process.pid}\\n`);\n" +
      'process.stdin.on("data", () => undefined);\nsetInterval(() => undefined, 50);',
  });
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

it("passes one snapshot of the configured microphone order to the recorder", async () => {
  const { binary, take } = recorder({
    sh: 'printf \'%s\\n\' "$@" > "$2.args"\necho ready\nread line\nexit 0',
    js:
      'fs.writeFileSync(`${take}.args`, `${process.argv.slice(2).join("\\n")}\\n`);\n' +
      'console.log("ready");\nprocess.stdin.once("data", () => process.exit(0));',
  });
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
});
