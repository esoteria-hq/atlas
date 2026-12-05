// The user's own environment, as their login shell sets it up, for a program the app starts that
// must find what the user installed: an app opened from the Dock or Finder gets launchd's short
// PATH (/usr/bin:/bin:/usr/sbin:/sbin), which holds neither Homebrew's tools nor `~/.local/bin`,
// where Claude Code and Codex install. Coding jobs read it, and so does setting Atlas up on this
// computer (`self-hosting/`).
import { spawn } from "node:child_process";
import { posix } from "node:path";

export type Environment = Record<string, string | undefined>;

/** How the computer's shell runs a command (`mac-commands/shell.ts`, `shellOf`). */
export type ShellOf = (command: string) => { program: string; args: string[] };

/** What the login shell prints before its environment, past anything its startup files print. */
const ENVIRONMENT_FOLLOWS = "atlas-environment-follows";

/** The user's environment as their login shell (`shell`) sets it up; the app's own (`fallback`)
 * when it can't say. */
export function loginEnvironment(
  shell: ShellOf,
  fallback: Environment,
  home: string,
): Promise<Environment> {
  return new Promise((resolve) => {
    const { program, args } = shell(`printf '%s\\0' ${ENVIRONMENT_FOLLOWS}; /usr/bin/env -0`);
    const child = spawn(program, args, {
      cwd: home,
      env: fallback,
      stdio: ["ignore", "pipe", "ignore"],
      windowsHide: true,
    });
    const chunks: Buffer[] = [];
    child.stdout.on("data", (chunk: Buffer) => chunks.push(chunk));
    child.on("error", () => resolve(fallback));
    child.on("close", (code) => {
      const text = Buffer.concat(chunks).toString();
      const at = text.indexOf(`${ENVIRONMENT_FOLLOWS}\0`);
      if (code !== 0 || at < 0) return resolve(fallback);
      const entries = text.slice(at + ENVIRONMENT_FOLLOWS.length + 1).split("\0");
      const pairs = entries.flatMap((entry): [string, string][] => {
        const equals = entry.indexOf("=");
        return equals > 0 ? [[entry.slice(0, equals), entry.slice(equals + 1)]] : [];
      });
      resolve(Object.fromEntries(pairs));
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
