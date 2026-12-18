// Sandboxed workspace shell handlers (`code.shell`, `code.shell_check`, `code.shell_stop`) and
// background job lifecycle management for Atlas Code.
import { type ChildProcess, spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { mkdtempSync, realpathSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { StringDecoder } from "node:string_decoder";
import {
  CODE_SHELL_MAX_SECONDS,
  type CodeShellResult,
  type CodeShellStopResult,
} from "../../contract/generated";
import type { JobBox } from "../coding-jobs/job-box";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { stopFamily } from "../mac-commands/family";
import { killTreeNow } from "../mac-commands/shell";
import { classifyShellCommand } from "./shell-policy";
import { resolveWorkspacePath, resolveWorkspaceRoot, spillOutput } from "./workspace";

const DRAIN_MS = 200;
const KEPT_ENDED_JOBS = 20;
const MAX_SHELL_CAPTURE_BYTES = 4 * 1024 * 1024;

type CodeShellHandlers = Pick<
  DeviceHandlers,
  "code.shell" | "code.shell_check" | "code.shell_stop"
>;

interface ShellOpsConfig {
  env: Record<string, string | undefined>;
  shell: (command: string) => { program: string; args: string[] };
  boxShell: (command: string) => { program: string; args: string[] };
  box?: JobBox | undefined;
  offLimits?: ((real: string) => boolean) | undefined;
  stop?: ((pid: number) => Promise<void>) | undefined;
  killNow?: ((pid: number) => void) | undefined;
  maxInlineChars: number;
  tempsDir?: string | undefined;
  onOutput?:
    ((chunk: string, meta: { workspace: string; jobId: string | null }) => void) | undefined;
}

interface CodeShellOps {
  handlers: CodeShellHandlers;
  busy(): boolean;
  stopAll(): void;
}

type WaitUntil = "end" | "first output" | RegExp;

interface ShellOutputBuffer {
  add(chunk: Buffer): void;
  text(): string;
  length(): number;
}

interface ShellJob {
  id: string | null;
  child: ChildProcess;
  workspace: string;
  sandboxed: boolean;
  ownTemp: string | null;
  output: ShellOutputBuffer;
  code: number | null;
  running: boolean;
  ended: Promise<void>;
  changed: Set<() => void>;
}

/** Creates the sandboxed shell execution handlers and background job lifecycle controller. */
export function createShellOps(config: ShellOpsConfig): CodeShellOps {
  const jobs = new Map<string, ShellJob>();
  const live = new Set<ShellJob>();
  const stop = config.stop ?? stopFamily;
  const killNow = config.killNow ?? killTreeNow(process.platform);

  const cleanupTemp = (dir: string | null) => {
    if (!dir) return;
    try {
      rmSync(dir, { recursive: true, force: true });
    } catch {
      // Best-effort cleanup of per-command temp directory.
    }
  };

  const startShellJob = ({
    workspace,
    cwd,
    command,
    unsandboxed,
  }: {
    workspace: string;
    cwd: string;
    command: string;
    unsandboxed: boolean;
  }): ShellJob => {
    let program: string;
    let args: string[];
    let env: Record<string, string | undefined> = config.env;
    let sandboxed = false;
    let ownTemp: string | null = null;

    if (!unsandboxed) {
      if (!config.box) {
        throw new DeviceRefused(
          "failed",
          "No sandbox is available on this computer; pass unsandboxed: true to run without a sandbox.",
        );
      }
      const baseTemp = realpathSync(config.tempsDir ?? tmpdir());
      ownTemp = mkdtempSync(join(baseTemp, "atlas-code-"));
      const shellCmd = config.boxShell(command);
      const boxed = config.box.around({
        folder: workspace,
        agent: "atlas",
        temp: ownTemp,
        project: null,
        path: config.env["PATH"],
        wholeFolder: true,
      });
      if ("refused" in boxed) {
        cleanupTemp(ownTemp);
        throw new DeviceRefused("failed", boxed.refused);
      }
      program = boxed.program;
      args = [...boxed.args, shellCmd.program, ...shellCmd.args];
      env = { ...config.env, TMPDIR: ownTemp };
      sandboxed = true;
    } else {
      const shellCmd = config.shell(command);
      program = shellCmd.program;
      args = shellCmd.args;
    }

    const child = spawn(program, args, {
      cwd,
      env,
      detached: process.platform !== "win32",
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });

    const changed = new Set<() => void>();
    const wake = () => {
      for (const listener of [...changed]) listener();
    };
    const output = makeOutputBuffer();

    const job: ShellJob = {
      id: null,
      child,
      workspace,
      sandboxed,
      ownTemp,
      output,
      code: null,
      running: true,
      ended: Promise.resolve(),
      changed,
    };
    live.add(job);

    const attachStream = (stream: NodeJS.ReadableStream | null) => {
      if (!stream) return;
      const decoder = config.onOutput ? new StringDecoder("utf8") : null;
      stream.on("data", (chunk: Buffer) => {
        output.add(chunk);
        if (config.onOutput && decoder) {
          const text = decoder.write(chunk);
          if (text.length > 0) {
            config.onOutput(text, { workspace, jobId: job.id });
          }
        }
        wake();
      });
      if (config.onOutput && decoder) {
        const emit = config.onOutput;
        stream.on("end", () => {
          const tail = decoder.end();
          if (tail.length > 0) {
            emit(tail, { workspace, jobId: job.id });
          }
        });
      }
    };
    attachStream(child.stdout);
    attachStream(child.stderr);

    job.ended = new Promise<void>((resolve) => {
      const done = () => {
        live.delete(job);
        cleanupTemp(job.ownTemp);
        job.ownTemp = null;
        if (!job.running) return;
        job.running = false;
        wake();
        resolve();
      };
      child.on("exit", (exitCode) => {
        job.code = exitCode;
        setTimeout(done, DRAIN_MS);
      });
      child.on("close", done);
      child.on("error", (error) => {
        output.add(Buffer.from(`${error.message}\n`, "utf8"));
        done();
      });
    });

    return job;
  };

  const stopShellJob = async (job: ShellJob) => {
    if (job.running && job.child.pid !== undefined) {
      await stop(job.child.pid);
    }
    await Promise.race([job.ended, new Promise((resolve) => setTimeout(resolve, 2_000))]);
    job.running = false;
    cleanupTemp(job.ownTemp);
    job.ownTemp = null;
  };

  const keepJob = (job: ShellJob): string => {
    const id = randomUUID();
    job.id = id;
    jobs.set(id, job);
    const ended = [...jobs].filter(([, each]) => !each.running);
    for (const [oldId] of ended.slice(0, Math.max(0, ended.length - KEPT_ENDED_JOBS))) {
      jobs.delete(oldId);
    }
    return id;
  };

  const findJob = (jobId: string): ShellJob => {
    const job = jobs.get(jobId);
    if (!job) {
      throw new DeviceRefused("not_found", "This computer has no shell job with that id.");
    }
    return job;
  };

  const formatJobOutput = (job: ShellJob) =>
    spillOutput(job.workspace, "shell", job.output.text(), config.maxInlineChars);

  const handlers: CodeShellHandlers = {
    "code.shell": async (params, signal): Promise<CodeShellResult> => {
      const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
      const workDir = params.cwd
        ? resolveWorkspacePath(root, params.cwd, {
            mustExist: true,
            offLimits: config.offLimits,
          }).real
        : root;
      if (!statSync(workDir).isDirectory()) {
        throw new DeviceRefused("bad_request", `cwd is not a directory: ${params.cwd}`);
      }

      const classified = classifyShellCommand(params.command);
      if (classified.safety === "forbidden") {
        throw new DeviceRefused("off_limits", classified.reason);
      }

      const seconds = Math.max(0, Math.min(CODE_SHELL_MAX_SECONDS, params.seconds ?? 120));
      const background = params.background ?? false;
      const unsandboxed = params.unsandboxed ?? false;

      if (signal?.aborted) {
        return {
          job_id: null,
          running: false,
          exit_code: null,
          output: "",
          timed_out: false,
          truncated: false,
          sandboxed: !unsandboxed,
          spilled_path: null,
        };
      }

      const job = startShellJob({
        workspace: root,
        cwd: workDir,
        command: params.command,
        unsandboxed,
      });
      await waitOnJob({
        job,
        seconds,
        until: background ? "first output" : "end",
        ...(signal !== undefined && { signal }),
      });

      if (signal?.aborted) {
        if (job.running) await stopShellJob(job);
        const spilled = formatJobOutput(job);
        return {
          job_id: null,
          running: false,
          exit_code: null,
          output: spilled.text,
          timed_out: false,
          truncated: spilled.truncated,
          sandboxed: job.sandboxed,
          spilled_path: spilled.spilledPath,
        };
      }

      if (background && job.running) {
        const jobId = keepJob(job);
        const spilled = formatJobOutput(job);
        return {
          job_id: jobId,
          running: true,
          exit_code: null,
          output: spilled.text,
          timed_out: false,
          truncated: spilled.truncated,
          sandboxed: job.sandboxed,
          spilled_path: spilled.spilledPath,
        };
      }

      const timedOut = job.running;
      if (timedOut) {
        await stopShellJob(job);
      }
      const spilled = formatJobOutput(job);
      return {
        job_id: null,
        running: false,
        exit_code: timedOut ? null : job.code,
        output: spilled.text,
        timed_out: timedOut,
        truncated: spilled.truncated,
        sandboxed: job.sandboxed,
        spilled_path: spilled.spilledPath,
      };
    },

    "code.shell_check": async (params, signal): Promise<CodeShellResult> => {
      const job = findJob(params.job_id);
      const seconds = Math.max(0, Math.min(CODE_SHELL_MAX_SECONDS, params.seconds ?? 30));
      const matcher = compilePattern(params.pattern);
      await waitOnJob({
        job,
        seconds,
        until: matcher ?? "end",
        ...(signal !== undefined && { signal }),
      });
      const spilled = formatJobOutput(job);
      return {
        job_id: params.job_id,
        running: job.running,
        exit_code: job.running ? null : job.code,
        output: spilled.text,
        timed_out: false,
        truncated: spilled.truncated,
        sandboxed: job.sandboxed,
        spilled_path: spilled.spilledPath,
      };
    },

    "code.shell_stop": async (params): Promise<CodeShellStopResult> => {
      const job = findJob(params.job_id);
      await stopShellJob(job);
      const spilled = formatJobOutput(job);
      return {
        job_id: params.job_id,
        stopped: true,
        output: spilled.text,
        exit_code: job.code,
      };
    },
  };

  return {
    handlers,
    busy: () => [...live].some((job) => job.running),
    stopAll: () => {
      for (const job of live) {
        if (job.child.pid !== undefined) {
          killNow(job.child.pid);
        }
        cleanupTemp(job.ownTemp);
        job.ownTemp = null;
      }
    },
  };
}

function makeOutputBuffer(): ShellOutputBuffer {
  const chunks: Buffer[] = [];
  let bytes = 0;
  let capped = false;
  return {
    add: (chunk) => {
      if (capped) return;
      if (bytes + chunk.length > MAX_SHELL_CAPTURE_BYTES) {
        const remaining = MAX_SHELL_CAPTURE_BYTES - bytes;
        if (remaining > 0) chunks.push(chunk.subarray(0, remaining));
        bytes = MAX_SHELL_CAPTURE_BYTES;
        capped = true;
        return;
      }
      chunks.push(chunk);
      bytes += chunk.length;
    },
    text: () => Buffer.concat(chunks).toString("utf8"),
    length: () => bytes,
  };
}

function waitOnJob({
  job,
  seconds,
  until,
  signal,
}: {
  job: ShellJob;
  seconds: number;
  until: WaitUntil;
  signal?: AbortSignal;
}): Promise<void> {
  return new Promise<void>((resolve) => {
    if (signal?.aborted) {
      resolve();
      return;
    }
    const check = () => {
      if (!job.running) {
        finish();
        return;
      }
      if (until === "first output" && job.output.length() > 0) {
        finish();
        return;
      }
      if (until instanceof RegExp && until.test(job.output.text())) {
        finish();
      }
    };
    const onAbort = () => finish();
    const timer = setTimeout(() => finish(), seconds * 1000);
    const finish = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      job.changed.delete(check);
      resolve();
    };
    signal?.addEventListener("abort", onAbort, { once: true });
    job.changed.add(check);
    check();
  });
}

function compilePattern(pattern: string | null | undefined): RegExp | null {
  if (!pattern) return null;
  try {
    return new RegExp(pattern);
  } catch {
    throw new DeviceRefused("bad_request", "The pattern is not a valid regular expression.");
  }
}
