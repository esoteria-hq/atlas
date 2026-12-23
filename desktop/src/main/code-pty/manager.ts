// Process-managed interactive PTY sessions for Atlas Code's embedded terminal.
import { type ChildProcess, spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { homedir } from "node:os";
import type { Writable } from "node:stream";
import { StringDecoder } from "node:string_decoder";
import type {
  CodePtyCreateParams,
  CodePtyCreateResult,
  CodePtyDataEvent,
  CodePtyExitEvent,
} from "../../preload/edges/code-pty";
import { stopFamily, stopFamilyNow } from "../mac-commands/family";
import {
  buildPtyEnv,
  clampGridDimension,
  DEFAULT_COLS,
  DEFAULT_ROWS,
  MAX_COLS,
  MAX_ROWS,
  MIN_COLS,
  MIN_ROWS,
  PTY_BRIDGE_SCRIPT,
  resolveInteractiveShell,
  resolvePythonBinary,
  validatePtyCwd,
} from "./pty-script";

const MAX_ACTIVE_PTYS = 24;
const GRACEFUL_KILL_MS = 400;

interface PtySession {
  readonly id: string;
  readonly ownerId: number;
  readonly cwd: string;
  readonly shell: string;
  readonly child: ChildProcess;
  readonly ctrl: Writable | null;
  readonly decoder: StringDecoder;
  readonly ended: Promise<void>;
  exited: boolean;
}

export interface CodePtyManagerOptions {
  onData: (ownerId: number, event: CodePtyDataEvent) => void;
  onExit: (ownerId: number, event: CodePtyExitEvent) => void;
  platform?: NodeJS.Platform;
  home?: string;
  env?: Record<string, string | undefined>;
  python?: string;
  shell?: string;
  maxSessions?: number;
}

/** Owns live interactive PTY sessions keyed by id and isolated per owning window. */
export class CodePtyManager {
  private readonly sessions = new Map<string, PtySession>();
  private readonly onData: CodePtyManagerOptions["onData"];
  private readonly onExit: CodePtyManagerOptions["onExit"];
  private readonly platform: NodeJS.Platform;
  private readonly home: string;
  private readonly env: Record<string, string | undefined>;
  private readonly python: string | undefined;
  private readonly shellOverride: string | undefined;
  private readonly maxSessions: number;

  constructor(options: CodePtyManagerOptions) {
    this.onData = options.onData;
    this.onExit = options.onExit;
    this.platform = options.platform ?? process.platform;
    this.home = options.home ?? homedir();
    this.env = options.env ?? process.env;
    this.python = options.python;
    this.shellOverride = options.shell;
    this.maxSessions = options.maxSessions ?? MAX_ACTIVE_PTYS;
  }

  activeCount(): number {
    return this.sessions.size;
  }

  async create(ownerId: number, params: CodePtyCreateParams): Promise<CodePtyCreateResult> {
    if (this.platform === "win32") {
      return { ok: false, error: "Interactive PTY terminals require macOS or Linux." };
    }
    if (this.sessions.size >= this.maxSessions) {
      return {
        ok: false,
        error: `Too many open terminals (${this.maxSessions}). Close one before opening another.`,
      };
    }

    const cwdCheck = validatePtyCwd(params?.cwd, this.home);
    if (!cwdCheck.ok) return cwdCheck;

    const cols = clampGridDimension(params?.cols, DEFAULT_COLS, MIN_COLS, MAX_COLS);
    const rows = clampGridDimension(params?.rows, DEFAULT_ROWS, MIN_ROWS, MAX_ROWS);
    const python = resolvePythonBinary(this.python);
    const shell = resolveInteractiveShell(this.platform, this.env, this.shellOverride);
    const ptyEnv = buildPtyEnv(this.env, this.home);

    const child = spawn(
      python,
      ["-u", "-c", PTY_BRIDGE_SCRIPT, shell, String(cols), String(rows)],
      {
        cwd: cwdCheck.cwd,
        env: ptyEnv,
        detached: true,
        stdio: ["pipe", "pipe", "pipe", "pipe"],
        windowsHide: true,
      },
    );

    const started = await new Promise<{ ok: true; pid: number } | { ok: false; error: string }>(
      (resolve) => {
        const onSpawn = () => {
          child.off("error", onError);
          resolve({ ok: true, pid: child.pid ?? 0 });
        };
        const onError = (error: Error) => {
          child.off("spawn", onSpawn);
          resolve({
            ok: false,
            error: `Atlas couldn't start the interactive terminal: ${error.message}`,
          });
        };
        child.once("spawn", onSpawn);
        child.once("error", onError);
      },
    );

    if (!started.ok) return started;

    const ptyId = randomUUID();
    const ctrl = isWritable(child.stdio[3]) ? child.stdio[3] : null;
    const decoder = new StringDecoder("utf8");

    // Ignore EPIPE on stdin/ctrl if the shell exits while writes are in flight.
    child.stdin?.on("error", () => undefined);
    ctrl?.on("error", () => undefined);

    let finishEnded: () => void = () => undefined;
    const ended = new Promise<void>((resolve) => {
      finishEnded = resolve;
    });

    const session: PtySession = {
      id: ptyId,
      ownerId,
      cwd: cwdCheck.cwd,
      shell,
      child,
      ctrl,
      decoder,
      ended,
      exited: false,
    };
    this.sessions.set(ptyId, session);

    child.stdout?.on("data", (chunk: Buffer) => {
      const text = decoder.write(chunk);
      if (text.length > 0) {
        this.onData(ownerId, { ptyId, data: text });
      }
    });

    const finalize = (code: number | null) => {
      if (session.exited) return;
      session.exited = true;
      this.sessions.delete(ptyId);
      const tail = decoder.end();
      if (tail.length > 0) {
        this.onData(ownerId, { ptyId, data: tail });
      }
      this.onExit(ownerId, { ptyId, exitCode: code, signal: null });
      finishEnded();
    };

    child.once("close", (code) => finalize(code));
    child.once("error", () => finalize(null));

    return { ok: true, ptyId, pid: started.pid, cwd: cwdCheck.cwd, shell };
  }

  write(ownerId: number, ptyId: string, data: string): void {
    if (typeof ptyId !== "string" || typeof data !== "string" || data.length === 0) return;
    const session = this.sessions.get(ptyId);
    if (!session || session.ownerId !== ownerId || session.exited) return;
    if (session.child.stdin && !session.child.stdin.destroyed) {
      session.child.stdin.write(data, "utf8");
    }
  }

  resize(ownerId: number, ptyId: string, cols: number, rows: number): void {
    if (typeof ptyId !== "string") return;
    const session = this.sessions.get(ptyId);
    if (!session || session.ownerId !== ownerId || session.exited) return;
    const safeCols = clampGridDimension(cols, DEFAULT_COLS, MIN_COLS, MAX_COLS);
    const safeRows = clampGridDimension(rows, DEFAULT_ROWS, MIN_ROWS, MAX_ROWS);
    if (session.ctrl && !session.ctrl.destroyed) {
      session.ctrl.write(`${JSON.stringify({ type: "resize", cols: safeCols, rows: safeRows })}\n`);
    }
  }

  async kill(ownerId: number, ptyId: string): Promise<void> {
    if (typeof ptyId !== "string") return;
    const session = this.sessions.get(ptyId);
    if (!session || session.ownerId !== ownerId) return;
    await this.terminateSession(session);
  }

  async killOwner(ownerId: number): Promise<void> {
    const owned = [...this.sessions.values()].filter((session) => session.ownerId === ownerId);
    await Promise.all(owned.map((session) => this.terminateSession(session)));
  }

  killAllNow(): void {
    const active = [...this.sessions.values()];
    this.sessions.clear();
    for (const session of active) {
      session.exited = true;
      try {
        session.ctrl?.write('{"type":"kill"}\n');
      } catch {
        // Best-effort shutdown signal.
      }
      if (session.child.pid !== undefined) {
        stopFamilyNow(session.child.pid);
      }
    }
  }

  private async terminateSession(session: PtySession): Promise<void> {
    if (session.exited) return;
    try {
      if (session.ctrl && !session.ctrl.destroyed) {
        session.ctrl.write('{"type":"kill"}\n');
      }
      if (session.child.stdin && !session.child.stdin.destroyed) {
        session.child.stdin.end();
      }
    } catch {
      // Process may already be closing.
    }
    await Promise.race([
      session.ended,
      new Promise<void>((resolve) => setTimeout(resolve, GRACEFUL_KILL_MS)),
    ]);
    if (!session.exited && session.child.pid !== undefined) {
      await stopFamily(session.child.pid);
    }
    await Promise.race([session.ended, new Promise<void>((resolve) => setTimeout(resolve, 1_000))]);
  }
}

function isWritable(stream: unknown): stream is Writable {
  return (
    typeof stream === "object" &&
    stream !== null &&
    "write" in stream &&
    typeof stream.write === "function"
  );
}
