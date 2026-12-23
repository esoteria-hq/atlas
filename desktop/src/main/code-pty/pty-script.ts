// POSIX PTY bridge script and shell/cwd/environment helpers for Atlas Code interactive terminals.
// Uses Python 3's standard library (`pty`, `termios`, `fcntl`) so Electron universal macOS and
// Linux builds carry zero native C++ addon ABI risk.
import { accessSync, constants, existsSync, realpathSync, statSync } from "node:fs";
import { isAbsolute } from "node:path";
import { withFullPath } from "../login-environment";

export const MIN_COLS = 2;
export const MAX_COLS = 500;
export const DEFAULT_COLS = 80;
export const MIN_ROWS = 1;
export const MAX_ROWS = 200;
export const DEFAULT_ROWS = 24;

const PYTHON_CANDIDATES = [
  "/usr/bin/python3",
  "/opt/homebrew/bin/python3",
  "/usr/local/bin/python3",
] as const;

/** Self-contained Python 3 POSIX PTY bridge:
 * - fd 0 (stdin) carries raw terminal input bytes straight to the PTY master
 * - fd 1 (stdout) carries raw PTY master output bytes back to Node
 * - fd 3 (control pipe) carries newline-delimited JSON commands (`resize`, `kill`)
 */
export const PTY_BRIDGE_SCRIPT = `
import errno, fcntl, json, os, pty, select, signal, struct, sys, termios, time

def set_winsize(fd, rows, cols):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

def write_all(fd, data):
    view = memoryview(data)
    while view:
        try:
            n = os.write(fd, view)
            if n <= 0:
                return False
            view = view[n:]
        except BlockingIOError:
            select.select([], [fd], [], 0.25)
        except InterruptedError:
            continue
        except OSError:
            return False
    return True

def exit_from_status(status):
    if os.WIFEXITED(status):
        return os.WEXITSTATUS(status)
    if os.WIFSIGNALED(status):
        return 128 + os.WTERMSIG(status)
    return 0

def main():
    shell = sys.argv[1]
    cols = max(2, min(500, int(sys.argv[2])))
    rows = max(1, min(200, int(sys.argv[3])))
    ctrl_fd = 3

    master_fd, slave_fd = pty.openpty()
    set_winsize(slave_fd, rows, cols)

    pid = os.fork()
    if pid == 0:
        os.close(master_fd)
        try:
            os.close(ctrl_fd)
        except OSError:
            pass
        os.setsid()
        fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
        os.dup2(slave_fd, 0)
        os.dup2(slave_fd, 1)
        os.dup2(slave_fd, 2)
        if slave_fd > 2:
            os.close(slave_fd)
        base = os.path.basename(shell)
        args = [shell, "-l"] if base in ("bash", "zsh", "fish", "ksh") else [shell]
        os.execv(shell, args)
        os._exit(127)

    os.close(slave_fd)
    os.set_blocking(master_fd, False)
    os.set_blocking(0, False)
    os.set_blocking(ctrl_fd, False)

    stop_at = None
    def terminate(_sig=None, _frame=None):
        nonlocal stop_at
        if stop_at is None:
            stop_at = time.monotonic()
        for sig in (signal.SIGHUP, signal.SIGTERM):
            try:
                os.killpg(pid, sig)
            except ProcessLookupError:
                pass

    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGHUP, terminate)
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)

    watch = [master_fd, 0, ctrl_fd]
    ctrl_buf = b""
    reaped_status = None

    while master_fd in watch:
        try:
            readable, _, _ = select.select(watch, [], [], 0.25)
        except InterruptedError:
            continue
        except (OSError, ValueError):
            break

        if master_fd in readable:
            try:
                chunk = os.read(master_fd, 65536)
            except BlockingIOError:
                chunk = None
            except OSError as exc:
                if exc.errno == errno.EIO:
                    chunk = b""
                else:
                    break
            if chunk == b"":
                break
            if chunk:
                if not write_all(1, chunk):
                    terminate()
                    break

        if 0 in readable:
            try:
                chunk = os.read(0, 65536)
            except BlockingIOError:
                chunk = None
            except OSError:
                chunk = b""
            if chunk == b"":
                watch.remove(0)
                terminate()
            elif chunk:
                if not write_all(master_fd, chunk):
                    break

        if ctrl_fd in readable:
            try:
                chunk = os.read(ctrl_fd, 4096)
            except BlockingIOError:
                chunk = None
            except OSError:
                chunk = b""
            if chunk == b"":
                watch.remove(ctrl_fd)
            elif chunk:
                ctrl_buf += chunk
                while b"\\n" in ctrl_buf:
                    line, ctrl_buf = ctrl_buf.split(b"\\n", 1)
                    if not line:
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8", "replace"))
                    except ValueError:
                        continue
                    kind = msg.get("type")
                    if kind == "resize":
                        c = max(2, min(500, int(msg.get("cols", cols))))
                        r = max(1, min(200, int(msg.get("rows", rows))))
                        cols, rows = c, r
                        try:
                            set_winsize(master_fd, rows, cols)
                        except OSError:
                            pass
                    elif kind == "kill":
                        terminate()

        if stop_at is not None:
            done_pid, status = os.waitpid(pid, os.WNOHANG)
            if done_pid == pid:
                reaped_status = status
                break
            if time.monotonic() - stop_at > 1.0:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    try:
        os.close(master_fd)
    except OSError:
        pass
    if reaped_status is None:
        _, reaped_status = os.waitpid(pid, 0)
    sys.exit(exit_from_status(reaped_status))

main()
`.trim();

/** Clamps a terminal dimension to a safe positive integer within `[min, max]`. */
export function clampGridDimension(
  raw: unknown,
  fallback: number,
  min: number,
  max: number,
): number {
  if (typeof raw !== "number" || !Number.isFinite(raw)) return fallback;
  return Math.max(min, Math.min(max, Math.floor(raw)));
}

/** Validates and canonicalizes a PTY working directory; empty input falls back to `home`. */
export function validatePtyCwd(
  rawCwd: unknown,
  home: string,
): { ok: true; cwd: string } | { ok: false; error: string } {
  if (typeof rawCwd !== "string") {
    return { ok: false, error: "Working directory must be a string." };
  }
  const candidate = rawCwd.trim() || home;
  if (candidate.includes("\0")) {
    return { ok: false, error: "Working directory path is invalid." };
  }
  let real: string;
  try {
    real = realpathSync(candidate);
  } catch {
    return { ok: false, error: `Working directory does not exist: ${candidate}` };
  }
  try {
    if (!statSync(real).isDirectory()) {
      return { ok: false, error: `Working directory is not a folder: ${candidate}` };
    }
  } catch {
    return { ok: false, error: `Cannot inspect working directory: ${candidate}` };
  }
  return { ok: true, cwd: real };
}

function isExecutable(file: string): boolean {
  try {
    accessSync(file, constants.X_OK);
    return true;
  } catch {
    return false;
  }
}

/** Picks the user's preferred interactive login shell on macOS or Linux. */
export function resolveInteractiveShell(
  platform: NodeJS.Platform,
  env: Record<string, string | undefined>,
  override?: string,
): string {
  if (override && isAbsolute(override) && isExecutable(override)) return override;
  const userShell = env["SHELL"];
  if (userShell && isAbsolute(userShell) && isExecutable(userShell)) return userShell;
  const fallbacks =
    platform === "darwin" ? ["/bin/zsh", "/bin/bash", "/bin/sh"] : ["/bin/bash", "/bin/sh"];
  return (
    fallbacks.find((candidate) => existsSync(candidate) && isExecutable(candidate)) ?? "/bin/sh"
  );
}

/** Resolves a usable `python3` binary for the POSIX PTY bridge. */
export function resolvePythonBinary(override?: string): string {
  if (override) return override;
  for (const candidate of PYTHON_CANDIDATES) {
    if (existsSync(candidate) && isExecutable(candidate)) return candidate;
  }
  return "python3";
}

/** Builds a clean terminal environment with xterm-256color and full user PATH. */
export function buildPtyEnv(
  baseEnv: Record<string, string | undefined>,
  home: string,
): Record<string, string | undefined> {
  const merged = withFullPath(baseEnv, home);
  const { ELECTRON_RUN_AS_NODE: _ignored, ...rest } = merged;
  return {
    ...rest,
    TERM: "xterm-256color",
    COLORTERM: "truecolor",
    TERM_PROGRAM: "Atlas",
    LANG: merged["LANG"] || "en_US.UTF-8",
  };
}
