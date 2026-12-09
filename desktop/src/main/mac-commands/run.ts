// Commands on this Mac (`commands.run`), run by zsh inside the box
// (docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md).
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, rm } from "node:fs/promises";
import { join } from "node:path";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { boxProfile } from "./box";
import { stopFamily } from "./family";

export const SANDBOX_EXEC = "/usr/bin/sandbox-exec";
const PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin";
const KEEP_BYTES = 256 * 1024;
/** sandbox-exec's own exit when it can't apply a profile; it says why after "sandbox-exec:". */
const NO_BOX = 65;
/** zsh's arguments that run `command` under a hard cap of `seconds` of CPU time, which still holds
 * a process that slips out of the run's family, where stopping the family can't reach it. */
const cpuCapped = (seconds: number, command: string): string[] => [
  "-c",
  'ulimit -H -t "$1" && ulimit -S -t "$1" && shift && eval "$1"',
  "zsh",
  String(seconds),
  command,
];
const DRAIN_MS = 200;

export interface ProcessRunOptions {
  cwd: string;
  env: Record<string, string>;
  seconds: number;
  keepBytes: number;
  signal?: AbortSignal;
}

export interface ProcessRan {
  /** Output and errors together as they came, its start and end when `cut`. */
  output: string;
  /** Null when it was stopped. */
  code: number | null;
  timedOut: boolean;
  cut: boolean;
}

export type ProcessRun = (
  program: string,
  args: readonly string[],
  options: ProcessRunOptions,
) => Promise<ProcessRan>;

export interface CommandPorts {
  home: string;
  /** The macOS account's own home (`os.userInfo().homedir`), never HOME. */
  accountHome: string;
  user: string;
  atlasFolders: () => readonly string[];
  scratchRoot: string;
  hasSandboxExec: () => boolean;
  run: ProcessRun;
}

export function macCommands(ports: CommandPorts): Pick<DeviceHandlers, "commands.run"> {
  return {
    "commands.run": async ({ command, seconds }, signal) => {
      if (signal?.aborted) {
        return { output: "", exit_code: null, timed_out: false, cut: false };
      }
      if (!ports.hasSandboxExec()) {
        throw new DeviceRefused(
          "failed",
          "This Mac has no sandbox-exec to seal a command in, so nothing ran.",
        );
      }
      // macOS clears its temporary folders now and then, this one included.
      await mkdir(ports.scratchRoot, { recursive: true });
      const scratch = await mkdtemp(join(ports.scratchRoot, "run-"));
      try {
        const profile = boxProfile({
          scratch,
          home: ports.home,
          accountHome: ports.accountHome,
          atlasFolders: ports.atlasFolders(),
        });
        const ran = await ports.run(
          SANDBOX_EXEC,
          ["-p", profile, "/bin/zsh", "-f", ...cpuCapped(seconds, command)],
          {
            cwd: scratch,
            env: {
              HOME: ports.home,
              USER: ports.user,
              PATH,
              TMPDIR: `${scratch}/`,
              // zsh writes here-documents to /tmp/zsh unless told; the box lets it write only in
              // scratch.
              TMPPREFIX: `${scratch}/zsh`,
              LANG: "en_US.UTF-8",
            },
            seconds,
            keepBytes: KEEP_BYTES,
            ...(signal !== undefined && { signal }),
          },
        );
        if (ran.code === NO_BOX && ran.output.startsWith("sandbox-exec:")) {
          throw new DeviceRefused(
            "failed",
            `macOS wouldn't seal the command in its box, so nothing ran: ${ran.output.trim()}`,
          );
        }
        return { output: ran.output, exit_code: ran.code, timed_out: ran.timedOut, cut: ran.cut };
      } finally {
        await rm(scratch, { recursive: true, force: true });
      }
    },
  };
}

export function hasSandboxExec(): boolean {
  return existsSync(SANDBOX_EXEC);
}

/** Runs a process in its own process group, answered once it exits (its last output given
 * `DRAIN_MS`, as what it left running may hold the pipes open) or at its time limit; everything it
 * started is stopped either way. */
export const runProcess: ProcessRun = (program, args, { cwd, env, seconds, keepBytes, signal }) =>
  new Promise((resolve, reject) => {
    if (signal?.aborted) {
      resolve({ output: "", code: null, timedOut: false, cut: false });
      return;
    }
    const child = spawn(program, args, {
      cwd,
      env,
      detached: true,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    const output = keptOutput(keepBytes);
    child.stdout.on("data", output.add);
    child.stderr.on("data", output.add);
    let timedOut = false;
    let aborted = false;
    let code: number | null = null;
    let done = false;
    const onAbort = () => {
      aborted = true;
      void finish();
    };
    const finish = async () => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      if (child.pid !== undefined) await stopFamily(child.pid);
      child.stdout.destroy();
      child.stderr.destroy();
      const { text, cut } = output.text();
      resolve({ output: text, code: timedOut || aborted ? null : code, timedOut, cut });
    };
    signal?.addEventListener("abort", onAbort, { once: true });
    const timer = setTimeout(() => {
      timedOut = true;
      void finish();
    }, seconds * 1000);
    child.on("error", (error) => {
      done = true;
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      reject(error);
    });
    child.on("exit", (exitCode) => {
      code = exitCode;
      setTimeout(() => void finish(), DRAIN_MS);
    });
    child.on("close", () => void finish());
  });

/** Output as it comes: all of it up to `keepBytes`, else the first and last halves. */
export function keptOutput(keepBytes: number) {
  const half = Math.floor(keepBytes / 2);
  const start: Buffer[] = [];
  let startBytes = 0;
  let end = Buffer.alloc(0);
  let cut = false;
  return {
    add: (chunk: Buffer) => {
      const room = half - startBytes;
      if (room > 0) {
        start.push(chunk.subarray(0, room));
        startBytes += Math.min(room, chunk.length);
        chunk = chunk.subarray(room);
      }
      if (chunk.length === 0) return;
      end = Buffer.concat([end, chunk]);
      if (end.length > half) {
        end = end.subarray(end.length - half);
        cut = true;
      }
    },
    text: () => {
      if (!cut) return { text: Buffer.concat([...start, end]).toString("utf8"), cut };
      const head = Buffer.concat(start).toString("utf8");
      return { text: `${head}\n[… the middle is left out …]\n${end.toString("utf8")}`, cut };
    },
  };
}
