// The user's own environment, as their login shell sets it up: an app opened from the Dock or
// Finder gets launchd's short PATH, without Homebrew's tools or `~/.local/bin`.
import { spawn } from "node:child_process";
import { posix } from "node:path";

export type Environment = Record<string, string | undefined>;

export type ShellOf = (command: string) => { program: string; args: string[] };

/** What the login shell prints before its environment, past anything its startup files print. */
const ENVIRONMENT_FOLLOWS = "atlas-environment-follows";
/** How long to wait for a login shell before falling back to the app's own environment, so a slow
 * or stalled shell startup file never hangs startup or engine updates. */
const LOGIN_TIMEOUT_MS = 5_000;

/** The user's environment as their login shell (`shell`) sets it up; the app's own (`fallback`)
 * when it can't say or takes too long. */
export function loginEnvironment(
  shell: ShellOf,
  fallback: Environment,
  home: string,
  timeoutMs = LOGIN_TIMEOUT_MS,
): Promise<Environment> {
  return new Promise((resolve) => {
    const { program, args } = shell(`printf '%s\\0' ${ENVIRONMENT_FOLLOWS}; /usr/bin/env -0`);
    const child = spawn(program, args, {
      cwd: home,
      env: fallback,
      detached: process.platform !== "win32",
      stdio: ["ignore", "pipe", "ignore"],
      windowsHide: true,
    });
    let settled = false;
    const finish = (env: Environment) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve(env);
    };
    const timer = setTimeout(() => {
      if (child.pid !== undefined && process.platform !== "win32") {
        try {
          process.kill(-child.pid, "SIGTERM");
        } catch {
          child.kill();
        }
      } else {
        child.kill();
      }
      finish(fallback);
    }, timeoutMs);
    timer.unref();
    const chunks: Buffer[] = [];
    child.stdout.on("data", (chunk: Buffer) => chunks.push(chunk));
    child.on("error", () => finish(fallback));
    child.on("close", (code) => {
      const text = Buffer.concat(chunks).toString();
      const at = text.indexOf(`${ENVIRONMENT_FOLLOWS}\0`);
      if (code !== 0 || at < 0) return finish(fallback);
      const entries = text.slice(at + ENVIRONMENT_FOLLOWS.length + 1).split("\0");
      const pairs = entries.flatMap((entry): [string, string][] => {
        const equals = entry.indexOf("=");
        return equals > 0 ? [[entry.slice(0, equals), entry.slice(equals + 1)]] : [];
      });
      finish(Object.fromEntries(pairs));
    });
  });
}

/** `env` with the folders programs install to put after its own PATH: the user's `~/.local/bin`
 * (Claude Code's and Codex's installers), Homebrew's on either chip, and the system's. A folder
 * the PATH already holds keeps its place. */
export function withFullPath(env: Environment, home: string): Environment {
  const extra = [
    posix.join(home, ".local", "bin"),
    "/opt/homebrew/bin",
    "/usr/local/bin",
    "/usr/bin",
    "/bin",
    "/usr/sbin",
    "/sbin",
  ];
  const own = (env["PATH"] ?? "").split(":").filter(Boolean);
  const path = [...own, ...extra.filter((folder) => !own.includes(folder))];
  return { ...env, PATH: path.join(":") };
}
