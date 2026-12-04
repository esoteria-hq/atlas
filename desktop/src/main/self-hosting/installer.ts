// Setting Atlas up on this computer: the app's own copy of scripts/install.sh, run as a person
// would paste it but with `--no-app` (the app is here already) and `--machine`, whose
// tab-separated lines (`step <id> <words>`, `note`, `next`, `done`, `failed <code> <words>`) say
// how far it got (docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md). One run at
// a time: a second ask joins the one going. While it runs the app counts as busy, so an update
// never installs over it, and quitting stops it; the installer takes its lock back from a run
// that was stopped.
import { type ChildProcess, spawn } from "node:child_process";
import { createInterface } from "node:readline";
import type { NoBrowser, SetUp } from "../../shared/self-hosting";
import type { Environment } from "../login-environment";
import type { EsoteriaApps } from "./esoteria-apps";

/** The installer's exit code for an Atlas installed and running whose own Chrome didn't start
 * (scripts/install.sh, its head): setting up is done, with the installer's words for why (its
 * `failed` line) for the screen to show beside Next; holding the user here over the browser alone
 * would keep them from the rest of Atlas. */
const CHROME_DIDNT_START = 10;
const NO_BROWSER_WORDS = "Atlas's Chrome didn't start, so Atlas can't browse the web yet.";

export interface InstallerPorts {
  /** The installer: the app's own copy of scripts/install.sh. */
  readonly script: string;
  /** What it runs with: the user's environment with a full PATH, and the app's ATLAS_HOME. */
  environment(): Promise<Environment>;
  /** The IDs of Esoteria's desktop apps the build carries, added to its environment alone (not the
   * plans' programs'), for it to keep in the profile's key file. */
  readonly apps?: EsoteriaApps;
  /** Source override for development runs. */
  readonly from?: string;
  /** A packaged app installs the engine from its matching release tag. */
  readonly releaseVersion?: string;
  /** The desktop's log: what the installer said, which the user never reads. */
  log(line: string): void;
  /** The bash it runs under; macOS's own when not given. */
  readonly bash?: string;
}

export interface Installer {
  state(): SetUp;
  /** Each change of `state()`; returns the unsubscribe. */
  onChange(listener: (state: SetUp) => void): () => void;
  /** Starts the installer, or joins the run going; resolves with how it ended. */
  run(): Promise<SetUp>;
  /** Whether it is running. */
  busy(): boolean;
  /** Stops a run before returning: Atlas quitting. */
  stopAll(): void;
}

export function installer(ports: InstallerPorts): Installer {
  let state: SetUp = { phase: "idle" };
  let going: Promise<SetUp> | null = null;
  let child: ChildProcess | null = null;
  const listeners = new Set<(state: SetUp) => void>();
  const move = (next: SetUp) => {
    state = next;
    for (const listener of [...listeners]) listener(next);
  };

  const start = async (): Promise<SetUp> => {
    move({ phase: "running", step: null });
    const args = [ports.script, "--no-app", "--machine"];
    if (ports.from) args.push("--from", ports.from);
    if (ports.releaseVersion) args.push("--ref", `refs/tags/desktop-v${ports.releaseVersion}`);
    const env: Environment = { ...(await ports.environment()), ...ports.apps };
    return new Promise<SetUp>((resolve) => {
      const running = spawn(ports.bash ?? "/bin/bash", args, {
        env,
        cwd: env["HOME"],
        // Its own process group, so stopping it stops what it started (uv, git, curl).
        detached: true,
        stdio: ["ignore", "pipe", "pipe"],
      });
      child = running;
      let browser: NoBrowser = { says: NO_BROWSER_WORDS, command: null };
      const lines = createInterface({ input: running.stdout });
      lines.on("line", (line) => {
        const [kind, first, words, command] = line.split("\t");
        if (kind === "step" && first) move({ phase: "running", step: first });
        else ports.log(`[self-hosting] installer: ${line}`);
        if (kind === "failed" && first === String(CHROME_DIDNT_START) && words)
          browser = { says: words, command: command || null };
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
        end(
          code === 0
            ? { phase: "done" }
            : code === CHROME_DIDNT_START
              ? { phase: "done", browser }
              : { phase: "failed", code },
        );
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
      try {
        process.kill(-pid, "SIGTERM");
      } catch {
        // Gone already.
      }
    },
  };
}
