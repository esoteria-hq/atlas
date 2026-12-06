// Commands on this Mac (`commands.run`): one command run by zsh inside the box (`box.ts`), in a
// scratch folder of its own that is removed afterwards, with a clean environment, everything it
// started stopped when it ends or at its time limit (`family.ts`). Where sandbox-exec is missing or macOS won't set the
// box up, nothing runs (docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md).
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, rm } from "node:fs/promises";
import { join } from "node:path";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { boxProfile } from "./box";
import { stopFamily } from "./family";

export const SANDBOX_EXEC = "/usr/bin/sandbox-exec";
/** Where Homebrew's tools live first, then the system's. */
const PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin";
/** What a command may print before its middle is left out (the engine keeps less still). */
const KEEP_BYTES = 256 * 1024;
/** sandbox-exec's own exit when it can't apply a profile; it says why after "sandbox-exec:". */
const NO_BOX = 65;
/** zsh's script for a command (its first argument the seconds, its second the command): every
 * process it starts may use that much CPU time at most, a hard limit none can raise, so one that
 * slips out of the run's reach (`family.ts`) can't keep working. */
const CPU_LIMITED = 'ulimit -H -t "$1" && ulimit -S -t "$1" && shift && eval "$1"';
/** How long a command's last output may take to arrive once it has exited. */
const DRAIN_MS = 200;

export interface ProcessRunOptions {
  cwd: string;
  env: Record<string, string>;
  seconds: number;
  keepBytes: number;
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
  /** The macOS account's own home (`os.userInfo().homedir`), never read from HOME. */
  accountHome: string;
  /** The user's short name, as $USER. */
  user: string;
  /** Atlas's own folders, unreadable with where passwords are kept. */
  atlasFolders: () => readonly string[];
  /** Where each run's scratch folder is made, where it really is. */
  scratchRoot: string;
  hasSandboxExec: () => boolean;
  run: ProcessRun;
}

export function macCommands(ports: CommandPorts): Pick<DeviceHandlers, "commands.run"> {
  return {
    "commands.run": async ({ command, seconds }) => {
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
          ["-p", profile, "/bin/zsh", "-f", "-c", CPU_LIMITED, "zsh", String(seconds), command],
          {
            cwd: scratch,
            env: {
              HOME: ports.home,
              USER: ports.user,
              PATH,
              TMPDIR: `${scratch}/`,
              // Where zsh keeps a here-document while it runs: /tmp/zsh unless told, and the box
              // writes only in the scratch folder.
              TMPPREFIX: `${scratch}/zsh`,
              LANG: "en_US.UTF-8",
            },
            seconds,
            keepBytes: KEEP_BYTES,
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

/** Whether this Mac has sandbox-exec. */
export function hasSandboxExec(): boolean {
  return existsSync(SANDBOX_EXEC);
}

/** A process run in a process group of its own. It is answered once it exits (its last output
 * given `DRAIN_MS` to arrive, since what it left running may hold the pipes open for ever) or at
 * its time limit, and either way everything it started is stopped (`family.ts`); past
 * `keepBytes` of output only the start and end are kept. */
export const runProcess: ProcessRun = (program, args, { cwd, env, seconds, keepBytes }) =>
  new Promise((resolve, reject) => {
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
    let code: number | null = null;
    let done = false;
    const finish = async () => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (child.pid !== undefined) await stopFamily(child.pid);
      child.stdout.destroy();
      child.stderr.destroy();
      const { text, cut } = output.text();
      resolve({ output: text, code: timedOut ? null : code, timedOut, cut });
    };
    const timer = setTimeout(() => {
      timedOut = true;
      void finish();
    }, seconds * 1000);
    child.on("error", (error) => {
      done = true;
      clearTimeout(timer);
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
