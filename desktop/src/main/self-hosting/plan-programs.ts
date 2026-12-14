// The user's own Claude Code and Codex on this computer, which a Self-hosted Atlas reaches their
// Claude or ChatGPT plan through: whether
// each is installed and signed in to the plan, installing it (`plan-installs.ts`), and its own
// sign-in, which it opens in the user's browser itself. Atlas never reads their sign-in files:
// each program says whether it is signed in. The engine checks again when the user picks the plan
// (`model_key.use_subscription`); this is only what the first launch shows before then.
import { type ChildProcess, execFile, spawn } from "node:child_process";
import { accessSync, chmodSync, constants, mkdirSync, realpathSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import type { PlanName, PlanProgram, PlanStep, SignInFolder } from "../../shared/self-hosting";
import { isRecord, readJson } from "../../shared/narrow";
import type { Environment } from "../login-environment";
import { programFile } from "./plan-installs";

/** How long a status check may take: starting either program is about a second. */
const CHECK_MS = 20_000;
/** How long updating a plan's CLI may take (downloading a new build or npm package). */
const UPDATE_MS = 5 * 60_000;
const CODEX_INSTALLER_SH =
  'f=$(mktemp) || exit; curl -fsSL -o "$f" https://chatgpt.com/codex/install.sh && sh "$f"; s=$?; rm -f "$f"; exit $s';

interface UpdateCommand {
  readonly command: string;
  readonly args: readonly string[];
}

/** Picks the update command matching how `resolvedPath` was installed. */
export function planUpdateCommand(
  name: PlanName,
  resolvedPath: string,
  platform: NodeJS.Platform = process.platform,
): UpdateCommand {
  const normalized = resolvedPath.replace(/\\/g, "/").toLowerCase();
  const npm = platform === "win32" ? "npm.cmd" : "npm";
  if (name === "claude") {
    if (normalized.includes("node_modules/@anthropic-ai/claude-code")) {
      return { command: npm, args: ["install", "-g", "@anthropic-ai/claude-code@latest"] };
    }
    if (normalized.includes("/cellar/") || normalized.includes("/caskroom/")) {
      return { command: "brew", args: ["upgrade", "--cask", "claude-code"] };
    }
    return { command: resolvedPath, args: ["update"] };
  }
  if (normalized.includes("node_modules/@openai/codex")) {
    return { command: npm, args: ["install", "-g", "@openai/codex@latest"] };
  }
  if (normalized.includes("/cellar/") || normalized.includes("/caskroom/")) {
    return { command: "brew", args: ["upgrade", "codex"] };
  }
  if (platform === "win32") {
    return { command: npm, args: ["install", "-g", "@openai/codex@latest"] };
  }
  return { command: "sh", args: ["-c", CODEX_INSTALLER_SH] };
}

interface Program {
  readonly command: string;
  /** Where its installers put it besides the PATH, from the home folder or absolute: the engine's
   * own list (`INSTALL_PLACES`). */
  readonly places: readonly string[];
  readonly status: readonly string[];
  /** Whether its status says it is signed in to the plan, not with a key: from its standard
   * output, its error output and its exit code. */
  signedIn(status: { out: string; err: string; code: number | null }): boolean;
  readonly signIn: readonly string[];
  /** The variables naming the folder its sign-in lives in, which Atlas's own sign-in sets to
   * its folder: for Claude Code on a Mac, the Keychain entry's too, so it is never the
   * terminal's (`claude_subscription._signed`). */
  readonly folderVariables: readonly string[];
  /** The hosts its sign-in page is on: the one address Open again opens. */
  readonly signInHosts: readonly string[];
}

const PROGRAMS: Record<PlanName, Program> = {
  claude: {
    command: "claude",
    places: [
      ".local/bin/claude",
      ".claude/local/claude",
      ".npm-global/bin/claude",
      "/opt/homebrew/bin/claude",
      "/usr/local/bin/claude",
    ],
    status: ["auth", "status", "--json"],
    // Its JSON is on standard output; a first run may also say something on its error output.
    signedIn: ({ out }) => {
      let status: unknown;
      try {
        status = readJson(out);
      } catch {
        return false;
      }
      return (
        isRecord(status) && status["loggedIn"] === true && status["authMethod"] === "claude.ai"
      );
    },
    signIn: ["auth", "login", "--claudeai"],
    folderVariables: ["CLAUDE_CONFIG_DIR", "CLAUDE_SECURESTORAGE_CONFIG_DIR"],
    signInHosts: ["claude.ai"],
  },
  chatgpt: {
    command: "codex",
    places: [
      ".npm-global/bin/codex",
      ".local/bin/codex",
      "/opt/homebrew/bin/codex",
      "/usr/local/bin/codex",
    ],
    status: ["login", "status"],
    // "Logged in using ChatGPT", on either output as versions differ.
    signedIn: ({ out, err, code }) => code === 0 && /\bChatGPT\b/.test(`${out}\n${err}`),
    signIn: ["login"],
    folderVariables: ["CODEX_HOME"],
    signInHosts: ["auth.openai.com"],
  },
};

export interface PlanPorts {
  readonly home: string;
  /** This computer's Atlas folder (`atlas-home.ts`), where an account for Atlas alone signs in. */
  readonly atlasHome: string;
  /** The folder the installers' absolute places resolve under: "/" in the app, a throwaway
   * folder in a test, which this computer's own programs must never answer. */
  readonly root: string;
  environment(): Promise<Environment>;
  install(name: PlanName, env: Environment): Promise<void>;
  /** Runs a CLI update command; defaults to spawning it directly in the user's home folder. */
  runUpdate?(command: string, args: readonly string[], env: Environment): Promise<number | null>;
  open(url: string): Promise<void>;
  log(line: string): void;
}

export interface PlanPrograms {
  check(name: PlanName): Promise<PlanProgram>;
  install(name: PlanName): Promise<PlanStep>;
  /** Updates the installed CLI for `name` using its detected install method. */
  update(name: PlanName): Promise<PlanStep>;
  /** Starts the program's own sign-in, which opens the browser; resolves once it ends. From
   * `folder` "atlas", it signs in to Atlas's own folder for an account for Atlas alone, so the
   * login the user's terminal uses stays as it is. */
  signIn(name: PlanName, folder?: SignInFolder): Promise<PlanStep>;
  /** Opens the sign-in page of a sign-in going, again. */
  openAgain(name: PlanName): Promise<void>;
  cancel(name: PlanName): void;
  busy(): boolean;
  /** Stops every sign-in going: Atlas quitting. */
  stopAll(): void;
}

/** The program's file: the first on the PATH, else where its installers put it (under `home`, or
 * absolute under `root`); null when it isn't installed. On a PC it is the `.exe`, and its
 * installers put it in ~/.local/bin alone. */
export function findProgram(
  name: PlanName,
  env: Environment,
  home: string,
  root: string,
  platform: NodeJS.Platform = process.platform,
): string | null {
  const program = PROGRAMS[name];
  const pc = platform === "win32";
  const file = programFile(program.command, platform);
  // Windows spells it Path, and a copy of its environment keeps that spelling.
  const path = Object.entries(env).find(([key]) => key.toUpperCase() === "PATH")?.[1] ?? "";
  const onPath = path
    .split(pc ? ";" : ":")
    .filter(Boolean)
    .map((folder) => join(folder, file));
  const places = pc ? [join(".local", "bin", file)] : program.places;
  const placed = places.map((place) => join(place.startsWith("/") ? root : home, place));
  return [...onPath, ...placed].find(runnable) ?? null;
}

/** Atlas's own folder for the plan's program to sign in to an account for Atlas alone: the
 * engine's `paths.plan_sign_in_dir`, which runs every turn from it once the user chooses it. */
export function planSignInFolder(atlasHome: string, name: PlanName): string {
  return join(atlasHome, "plans", name);
}

/** Makes `folder` and plans/ above it the user's alone (0700), as the engine's credentials/ is:
 * the programs keep their logins there. A plans/ an older Atlas made open is closed too. */
function sealedFolder(folder: string): void {
  mkdirSync(folder, { recursive: true, mode: 0o700 });
  if (process.platform === "win32") return;
  chmodSync(dirname(folder), 0o700);
  chmodSync(folder, 0o700);
}

function runnable(path: string): boolean {
  try {
    accessSync(path, constants.X_OK);
    return true;
  } catch {
    return false;
  }
}

/** A page of the sign-in the program printed: the first https address on one of its hosts. */
export function signInPage(name: PlanName, said: string): string | null {
  for (const found of said.matchAll(/https:\/\/[^\s"'<>]+/g)) {
    let url: URL;
    try {
      url = new URL(found[0]);
    } catch {
      continue;
    }
    if (PROGRAMS[name].signInHosts.includes(url.hostname) && !url.username) return url.href;
  }
  return null;
}

interface SignInGoing {
  readonly child: ChildProcess;
  page: string | null;
  stopped: boolean;
}

export function planPrograms(ports: PlanPorts): PlanPrograms {
  const signIns = new Map<PlanName, SignInGoing>();
  const installing = new Map<PlanName, Promise<PlanStep>>();
  const updating = new Map<PlanName, Promise<PlanStep>>();

  const check = async (name: PlanName): Promise<PlanProgram> => {
    const env = await ports.environment();
    const file = findProgram(name, env, ports.home, ports.root);
    if (!file) return "missing";
    const program = PROGRAMS[name];
    const said = await new Promise<{ out: string; err: string; code: number | null }>((resolve) => {
      execFile(
        file,
        [...program.status],
        { env, cwd: ports.home, timeout: CHECK_MS, windowsHide: true },
        (error, stdout, stderr) => {
          const code = error ? (typeof error.code === "number" ? error.code : null) : 0;
          resolve({ out: stdout, err: stderr, code });
        },
      );
    });
    if (program.signedIn(said)) return "signed-in";
    ports.log(
      `[self-hosting] ${name}'s status: not signed in to the plan (exit ${String(said.code)}, ${said.out.length} + ${said.err.length} characters)`,
    );
    return "signed-out";
  };

  const installOnce = async (name: PlanName): Promise<PlanStep> => {
    try {
      await ports.install(name, await ports.environment());
      return "done";
    } catch (error) {
      ports.log(`[self-hosting] installing ${name} failed: ${String(error)}`);
      return "failed";
    } finally {
      installing.delete(name);
    }
  };
  const install = (name: PlanName): Promise<PlanStep> => {
    const going = installing.get(name) ?? installOnce(name);
    installing.set(name, going);
    return going;
  };

  const runUpdateCommand = (
    command: string,
    args: readonly string[],
    env: Environment,
  ): Promise<number | null> => {
    if (ports.runUpdate) return ports.runUpdate(command, args, env);
    return new Promise((resolve) => {
      const child = spawn(command, [...args], {
        env,
        cwd: ports.home,
        stdio: "ignore",
        windowsHide: true,
      });
      const timer = setTimeout(() => {
        child.kill();
      }, UPDATE_MS);
      timer.unref();
      child.on("error", () => {
        clearTimeout(timer);
        resolve(null);
      });
      child.on("close", (code) => {
        clearTimeout(timer);
        resolve(code);
      });
    });
  };

  const updateOnce = async (name: PlanName): Promise<PlanStep> => {
    try {
      const env = await ports.environment();
      const file = findProgram(name, env, ports.home, ports.root);
      if (!file) {
        ports.log(`[self-hosting] updating ${name} failed: program not found`);
        return "failed";
      }
      let resolved = file;
      try {
        resolved = realpathSync(file);
      } catch {
        // Keep the discovered path if symlink resolution fails.
      }
      const { command, args } = planUpdateCommand(name, resolved);
      const code = await runUpdateCommand(command, args, env);
      if (code !== 0) {
        ports.log(`[self-hosting] updating ${name} exited ${String(code)}`);
        return "failed";
      }
      return "done";
    } catch (error) {
      ports.log(`[self-hosting] updating ${name} failed: ${String(error)}`);
      return "failed";
    } finally {
      updating.delete(name);
    }
  };
  const update = (name: PlanName): Promise<PlanStep> => {
    const going = updating.get(name) ?? updateOnce(name);
    updating.set(name, going);
    return going;
  };

  const signIn = async (name: PlanName, folder: SignInFolder = "program"): Promise<PlanStep> => {
    const own = await ports.environment();
    const file = findProgram(name, own, ports.home, ports.root);
    if (!file) return "failed";
    let env = own;
    if (folder === "atlas") {
      const atlas = planSignInFolder(ports.atlasHome, name);
      sealedFolder(atlas);
      env = { ...own };
      for (const variable of PROGRAMS[name].folderVariables) env[variable] = atlas;
    }
    signIns.get(name)?.child.kill();
    return new Promise<PlanStep>((resolve) => {
      const child = spawn(file, [...PROGRAMS[name].signIn], {
        env,
        cwd: ports.home,
        stdio: ["ignore", "pipe", "pipe"],
        windowsHide: true,
      });
      const going: SignInGoing = { child, page: null, stopped: false };
      signIns.set(name, going);
      const hear = (chunk: Buffer) => {
        going.page ??= signInPage(name, chunk.toString());
      };
      child.stdout.on("data", hear);
      child.stderr.on("data", hear);
      const end = (step: PlanStep) => {
        if (signIns.get(name) === going) signIns.delete(name);
        resolve(step);
      };
      child.on("error", (error) => {
        ports.log(`[self-hosting] ${name}'s sign-in didn't start: ${error.message}`);
        end("failed");
      });
      child.on("close", (code) => {
        if (going.stopped) return end("cancelled");
        if (code === 0 && folder === "atlas") {
          rmSync(join(ports.atlasHome, "plans", `${name}.sign-out-due`), { force: true });
        }
        if (code !== 0) ports.log(`[self-hosting] ${name}'s sign-in exited ${String(code)}`);
        end(code === 0 ? "done" : "failed");
      });
    });
  };

  const cancel = (name: PlanName) => {
    const going = signIns.get(name);
    if (!going) return;
    going.stopped = true;
    going.child.kill();
  };

  return {
    check,
    install,
    update,
    signIn,
    openAgain: async (name) => {
      const page = signIns.get(name)?.page;
      if (page) await ports.open(page);
    },
    cancel,
    busy: () => installing.size > 0 || updating.size > 0,
    stopAll: () => {
      for (const name of [...signIns.keys()]) cancel(name);
    },
  };
}
