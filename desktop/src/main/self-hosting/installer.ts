// Setting Atlas up on this computer: the app's own copy of scripts/install.sh (install.ps1 on
// Windows), run as a person would paste it but with `--no-app` (the app is here already) and
// `--machine`, whose tab-separated lines (`step <id> <words>`, `progress <step id> <MB>`, `note`,
// `next`, `done`, `failed <code> <words> [<command> [<reason>]]`) say how far it got
// (docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md). One run at a time: a
// second ask joins the one going. While it runs the app counts as busy, so an update never
// installs over it, and quitting stops it; the installer takes its lock back from a run that was
// stopped.
import { type ChildProcess, spawn } from "node:child_process";
import { join } from "node:path";
import { createInterface } from "node:readline";
import {
  type CantRunHere,
  cantRunHere,
  type NoBrowser,
  type SetUp,
} from "../../shared/self-hosting";
import type { Environment } from "../login-environment";
import type { EsoteriaApps } from "./esoteria-apps";
import { killTreeNow } from "../mac-commands/shell";

/** The installer's exit code for an Atlas installed and running whose own Chrome didn't start. */
const CHROME_DIDNT_START = 10;
/** The installer's exit code for a computer Atlas can't run on; a PC's `failed` line says why. */
const CANT_RUN_HERE = 4;
const NO_BROWSER_WORDS = "Atlas's Chrome didn't start, so Atlas can't browse the web yet.";

/** Where the installer gets Atlas's code: a developer's source, or the commit a packaged app was
 * built from. */
export interface InstallerFlags {
  readonly from?: string;
  readonly ref?: string;
}

/** How this computer runs its installer, with the app's flags in that installer's spelling: bash
 * runs install.sh; Windows PowerShell runs install.ps1, which Bypass lets run whatever the PC's
 * policy for scripts is. */
export function installerCommand(
  platform: NodeJS.Platform,
  script: string,
  { from, ref }: InstallerFlags,
): { program: string; args: string[] } {
  if (platform === "win32") {
    const args = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script];
    args.push("-NoApp", "-Machine");
    if (from) args.push("-From", from);
    if (ref) args.push("-Ref", ref);
    return { program: "powershell.exe", args };
  }
  const args = [script, "--no-app", "--machine"];
  if (from) args.push("--from", from);
  if (ref) args.push("--ref", ref);
  return { program: "/bin/bash", args };
}

/** Where the app finds this computer's installer: in its resources once packaged
 * (scripts/package-desktop.mjs puts it there, where Windows's uninstaller runs it too), the
 * repository's in development. */
export function installerPath({
  platform,
  packaged,
  resources,
  appPath,
}: {
  platform: NodeJS.Platform;
  packaged: boolean;
  resources: string;
  appPath: string;
}): string {
  const name = platform === "win32" ? "install.ps1" : "install.sh";
  return packaged ? join(resources, name) : join(appPath, "..", "scripts", name);
}

export interface InstallerPorts {
  /** The installer, ready for a run: the app's own copy of scripts/install.sh, or install.ps1 on
   * Windows. */
  script(): string;
  /** What it runs with: the user's environment with a full PATH, and the app's ATLAS_HOME. */
  environment(): Promise<Environment>;
  /** The IDs of Esoteria's desktop apps the build carries, added to its environment alone (not the
   * plans' programs'), for it to keep in the profile's key file. */
  readonly apps?: EsoteriaApps;
  readonly from?: string;
  /** A packaged app's build commit: fetched by commit, never by its release tag, which can be
   * moved to other code. Null for a packaged app whose build stamp is missing or another
   * version's: a run fails rather than fetch whatever code the installer would pick. */
  readonly releaseCommit?: string | null;
  /** The desktop's log: what the installer said, which the user never reads. */
  log(line: string): void;
  /** This computer, which picks the installer's program and how a run is stopped; the one the
   * app runs on when not given. */
  readonly platform?: NodeJS.Platform;
}

export interface Installer {
  state(): SetUp;
  onChange(listener: (state: SetUp) => void): () => void;
  /** Starts the installer, or joins the run going; resolves with how it ended. */
  run(): Promise<SetUp>;
  busy(): boolean;
  /** Stops a run before returning: Atlas quitting. */
  stopAll(): void;
}

export function installer(ports: InstallerPorts): Installer {
  const platform = ports.platform ?? process.platform;
  let state: SetUp = { phase: "idle" };
  let going: Promise<SetUp> | null = null;
  let child: ChildProcess | null = null;
  /** The run Atlas stopped, whose failure has no code of its own: on Windows `taskkill` leaves it
   * exit code 1, which would read as the installer's. */
  let stopped: ChildProcess | null = null;
  const listeners = new Set<(state: SetUp) => void>();
  const move = (next: SetUp) => {
    state = next;
    for (const listener of [...listeners]) listener(next);
  };

  const start = async (): Promise<SetUp> => {
    if (ports.releaseCommit === null) {
      ports.log(
        "[self-hosting] this app doesn't say which commit it was built from (no build stamp for its version), so the installer didn't run",
      );
      move({ phase: "failed", code: null, unstamped: true });
      return state;
    }
    move({ phase: "running", step: null });
    let script: string;
    try {
      script = ports.script();
    } catch (error) {
      ports.log(`[self-hosting] the installer couldn't be written out: ${String(error)}`);
      move({ phase: "failed", code: null });
      return state;
    }
    const { program, args } = installerCommand(platform, script, {
      ...(ports.from !== undefined && { from: ports.from }),
      ...(ports.releaseCommit != null && { ref: ports.releaseCommit }),
    });
    // ATLAS_INSTALL_PARTS would have the installer run steps from elsewhere than the ones the app
    // carries beside it (install-unix/, install-windows/); Windows reads a name in any case.
    const env: Environment = Object.fromEntries(
      Object.entries({ ...(await ports.environment()), ...ports.apps }).filter(
        ([name]) => name.toUpperCase() !== "ATLAS_INSTALL_PARTS",
      ),
    );
    return new Promise<SetUp>((resolve) => {
      const running = spawn(program, args, {
        env,
        cwd: env["HOME"] ?? env["USERPROFILE"],
        // Its own process group on a Mac or Linux, so stopping it stops what it started (uv, git,
        // curl); Windows stops its process tree by its pid.
        detached: platform !== "win32",
        windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
      });
      child = running;
      let browser: NoBrowser = { says: NO_BROWSER_WORDS, command: null };
      let reason: CantRunHere | undefined;
      const lines = createInterface({ input: running.stdout });
      lines.on("line", (line) => {
        const [kind, first, words, command, why] = line.split("\t");
        if (kind === "step" && first) move({ phase: "running", step: first });
        else if (kind === "progress") {
          const downloaded = Number(words);
          if (state.phase === "running" && state.step === first && Number.isFinite(downloaded))
            move({ phase: "running", step: first, downloaded });
        } else ports.log(`[self-hosting] installer: ${line}`);
        if (kind === "failed" && first === String(CHROME_DIDNT_START) && words)
          browser = { says: words, command: command || null };
        if (kind === "failed" && first === String(CANT_RUN_HERE)) reason = cantRunHere(why);
      });
      running.stderr.on("data", (chunk: Buffer) =>
        ports.log(`[self-hosting] installer: ${chunk.toString().trimEnd()}`),
      );
      const end = (next: SetUp) => {
        if (child === running) child = null;
        move(next);
        resolve(next);
      };
      running.on("error", (error) => {
        ports.log(`[self-hosting] the installer didn't start: ${error.message}`);
        end({ phase: "failed", code: null });
      });
      running.on("close", (code) => {
        if (state.phase !== "running") return;
        // A run that finished as Atlas stopped it (a quit, an update's overdue stop) is done.
        if (code === 0) return end({ phase: "done" });
        if (code === CHROME_DIDNT_START) return end({ phase: "done", browser });
        if (stopped === running) return end({ phase: "failed", code: null });
        end({ phase: "failed", code, ...(code === CANT_RUN_HERE && reason && { reason }) });
      });
    });
  };

  return {
    state: () => state,
    onChange: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    run: () => {
      going ??= start().finally(() => {
        going = null;
      });
      return going;
    },
    busy: () => going !== null,
    stopAll: () => {
      const pid = child?.pid;
      if (pid === undefined) return;
      stopped = child;
      if (platform === "win32") {
        killTreeNow(platform)(pid);
        return;
      }
      try {
        process.kill(-pid, "SIGTERM");
      } catch {
        // Gone already.
      }
    },
  };
}
