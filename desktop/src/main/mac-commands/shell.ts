// Commands that may change this computer (`commands.shell`, `commands.check`, `commands.stop`), run
// as the user with their own environment: in the
// foreground until they end or their seconds pass, or in the background as a job, its output kept
// for a check. Running jobs count as busy, so an update never installs over one, and quitting
// kills every running command at once, a foreground one too
// (docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md).
import { type ChildProcess, execFile, execFileSync, spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { statSync } from "node:fs";
import { isAbsolute, join } from "node:path";
import type { DeviceHandlers } from "../device/asks";
import { DeviceRefused } from "../device/asks";
import { stopFamily } from "./family";
import { keptOutput } from "./run";

/** What a command or job may print before its middle is left out. */
const KEEP_BYTES = 256 * 1024;
/** How long a command's last output may take to arrive once it has exited. */
const DRAIN_MS = 200;
/** Ended jobs kept for a check, the oldest let go past this. */
const KEPT_ENDED = 20;

export interface ShellPorts {
  home: string;
  /** The user's own environment. */
  env: Record<string, string | undefined>;
  /** How the computer's shell runs a command: zsh on a Mac, the user's own on Linux, PowerShell
   * on Windows (`shellOf`). */
  shell: (command: string) => { program: string; args: string[] };
  /** Stops a job and everything it started. */
  stop?: (pid: number) => Promise<void>;
  /** Kills a command and its process group before returning: Atlas quitting can't wait. */
  killNow?: (pid: number) => void;
}

export interface MacShell {
  handlers: Pick<DeviceHandlers, "commands.shell" | "commands.check" | "commands.stop">;
  /** Whether a background job is running. */
  busy(): boolean;
  /** Kills every running command, foreground and background, before returning; Atlas quitting. */
  stopAll(): void;
}

interface Job {
  child: ChildProcess;
  output: ReturnType<typeof keptOutput>;
  code: number | null;
  running: boolean;
  /** Settles once the job has ended and its last output arrived. */
  ended: Promise<void>;
  /** Wakes whatever waits on the job: new output, or its end. */
  changed: Set<() => void>;
}

/** The computer's own shell for a command, as a login shell, so the user's PATH and tools are
 * there: zsh on a Mac; on Linux, where zsh is often missing, the user's own (`SHELL`), else bash;
 * PowerShell on Windows. */
export function shellOf(
  platform: NodeJS.Platform,
  env: Record<string, string | undefined> = process.env,
): ShellPorts["shell"] {
  if (platform === "win32")
    return (command) => ({
      program: "powershell.exe",
      args: ["-NoProfile", "-NonInteractive", "-Command", command],
    });
  const own = env["SHELL"];
  const program = platform === "linux" ? (own && isAbsolute(own) ? own : "/bin/bash") : "/bin/zsh";
  return (command) => ({ program, args: ["-l", "-c", command] });
}

/** The shell a coding job's commands run in inside its box, which reads none of the user's startup
 * files (the box can't read them, and keys are often exported there): zsh on a Mac; bash on
 * Linux, where zsh is often missing. */
export function boxShellOf(platform: NodeJS.Platform): ShellPorts["shell"] {
  if (platform === "darwin")
    return (command) => ({ program: "/bin/zsh", args: ["-f", "-c", command] });
  return (command) => ({ program: "/bin/bash", args: ["--noprofile", "--norc", "-c", command] });
}

/** Stops a job's whole process tree: its process group on a Mac, `taskkill /T` on Windows. */
export function stopTree(platform: NodeJS.Platform): (pid: number) => Promise<void> {
  if (platform !== "win32") return stopFamily;
  return (pid) =>
    new Promise((resolve) => {
      execFile("taskkill", ["/PID", String(pid), "/T", "/F"], { windowsHide: true }, () =>
        resolve(),
      );
    });
}

/** Kills a command's process tree before returning: its process group on a Mac, `taskkill /T`
 * on Windows. A child that left the group is left to `stopTree`, which quitting can't wait for. */
export function killTreeNow(platform: NodeJS.Platform): (pid: number) => void {
  if (platform === "win32") {
    return (pid) => {
      try {
        execFileSync("taskkill", ["/PID", String(pid), "/T", "/F"], {
          stdio: "ignore",
          timeout: 5_000,
          windowsHide: true,
        });
      } catch {
        // Already gone.
      }
    };
  }
  return (pid) => {
    for (const target of [-pid, pid]) {
      try {
        process.kill(target, "SIGKILL");
      } catch {
        // Already gone.
      }
    }
  };
}

export function macShell(ports: ShellPorts): MacShell {
  const jobs = new Map<string, Job>();
  // Every command still running, in the foreground or as a job.
  const live = new Set<Job>();
  const stop = ports.stop ?? stopFamily;
  const killNow = ports.killNow ?? killTreeNow(process.platform);

  const start = (command: string, cwd: string): Job => {
    const { program, args } = ports.shell(command);
    const child = spawn(program, args, {
      cwd,
      env: ports.env,
      detached: process.platform !== "win32",
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    const changed = new Set<() => void>();
    const wake = () => {
      for (const each of [...changed]) each();
    };
    const output = keptOutput(KEEP_BYTES);
    const heard = (chunk: Buffer) => {
      output.add(chunk);
      wake();
    };
    child.stdout?.on("data", heard);
    child.stderr?.on("data", heard);
    const job: Job = {
      child,
      output,
      code: null,
      running: true,
      ended: Promise.resolve(),
      changed,
    };
    live.add(job);
    job.ended = new Promise((resolve) => {
      const done = () => {
        live.delete(job);
        if (!job.running) return;
        job.running = false;
        wake();
        resolve();
      };
      child.on("exit", (code) => {
        job.code = code;
        setTimeout(done, DRAIN_MS);
      });
      child.on("close", done);
      child.on("error", (error) => {
        output.add(Buffer.from(`${error.message}\n`));
        done();
      });
    });
    return job;
  };

  /** Waits up to `seconds` for the job to end, for `pattern` to show in what it printed, or,
   * with `firstOutput`, for it to print anything. */
  const waitOn = ({
    job,
    seconds,
    pattern = null,
    firstOutput = false,
  }: {
    job: Job;
    seconds: number;
    pattern?: RegExp | null;
    firstOutput?: boolean;
  }) =>
    new Promise<void>((resolve) => {
      const check = () => {
        const { text } = job.output.text();
        if (!job.running || (pattern && pattern.test(text)) || (firstOutput && text)) finish();
      };
      const timer = setTimeout(() => finish(), seconds * 1000);
      const finish = () => {
        clearTimeout(timer);
        job.changed.delete(check);
        resolve();
      };
      job.changed.add(check);
      check();
    });

  const stopJob = async (job: Job) => {
    if (job.running && job.child.pid !== undefined) await stop(job.child.pid);
    await Promise.race([job.ended, new Promise((resolve) => setTimeout(resolve, 2_000))]);
    job.running = false;
  };

  const found = (id: string): Job => {
    const job = jobs.get(id);
    if (!job) throw new DeviceRefused("not_found", "This computer has no job with that id.");
    return job;
  };

  const keep = (job: Job): string => {
    const id = randomUUID();
    jobs.set(id, job);
    const ended = [...jobs].filter(([, each]) => !each.running);
    for (const [old] of ended.slice(0, Math.max(0, ended.length - KEPT_ENDED))) jobs.delete(old);
    return id;
  };

  const report = (job: Job) => {
    const { text, cut } = job.output.text();
    return { output: text, running: job.running, exit_code: job.running ? null : job.code, cut };
  };

  return {
    handlers: {
      "commands.shell": async ({ command, seconds, background, cwd }) => {
        const job = start(command, folderOf(cwd, ports.home));
        // A background start comes back at its first output: a dev server prints, then serves.
        await waitOn({ job, seconds, firstOutput: background });
        if (background && job.running) {
          return { ...report(job), timed_out: false, job_id: keep(job) };
        }
        const timedOut = job.running;
        if (timedOut) await stopJob(job);
        const { output, cut } = report(job);
        return {
          output,
          cut,
          exit_code: timedOut ? null : job.code,
          timed_out: timedOut,
          job_id: null,
          running: false,
        };
      },
      "commands.check": async ({ job_id, seconds, pattern }) => {
        const job = found(job_id);
        await waitOn({ job, seconds, pattern: patternOf(pattern) });
        return report(job);
      },
      "commands.stop": async ({ job_id }) => {
        const job = found(job_id);
        await stopJob(job);
        return report(job);
      },
    },
    busy: () => [...jobs.values()].some((job) => job.running),
    stopAll: () => {
      for (const job of live) {
        if (job.child.pid !== undefined) killNow(job.child.pid);
      }
    },
  };
}

/** The regular expression a check waits for, or none. */
function patternOf(pattern: string | null | undefined): RegExp | null {
  if (!pattern) return null;
  try {
    return new RegExp(pattern);
  } catch {
    throw new DeviceRefused("bad_request", "The pattern isn't a regular expression.");
  }
}

/** The folder a command starts in: the home folder unless named, `~` (or Windows's `~\\`) read as
 * the home folder and a relative path read from it, as the model writes paths; one that isn't a
 * folder here is refused before anything runs. */
function folderOf(cwd: string | null | undefined, home: string): string {
  if (!cwd || cwd === "~") return home;
  const folder = /^~[\\/]/.test(cwd)
    ? join(home, cwd.slice(2))
    : isAbsolute(cwd)
      ? cwd
      : join(home, cwd);
  let isFolder = false;
  try {
    isFolder = statSync(folder).isDirectory();
  } catch {
    // Not there.
  }
  if (!isFolder) {
    throw new DeviceRefused("bad_request", `The folder ${cwd} doesn't exist on this computer.`);
  }
  return folder;
}
