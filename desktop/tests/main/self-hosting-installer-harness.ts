// Shared stand-in installer and cleanup harness for the self-hosting installer and prewarm tests.
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { vi } from "vitest";
import {
  installer as createInstaller,
  type Installer,
  type InstallerPorts,
} from "../../src/main/self-hosting/installer";

export const ON_A_PC = process.platform === "win32";

export const GIVEN: Record<string, string | undefined> = ON_A_PC
  ? { ...process.env, ATLAS_HOME: "C:\\Users\\ada\\.atlas" }
  : { PATH: "/home/ada/.local/bin:/usr/bin:/bin", HOME: tmpdir(), ATLAS_HOME: "/home/ada/.atlas" };
export const environment = async () => GIVEN;
export const PATH_GIVEN = Object.entries(GIVEN).find(
  ([name]) => name.toUpperCase() === "PATH",
)?.[1];

export const FLAGS = ON_A_PC ? "-NoApp -Machine" : "--no-app --machine";
export const UPDATE = ON_A_PC ? "-Update" : "--update";
export const PREWARM_FLAGS = ON_A_PC ? "-Prewarm -Machine" : "--prewarm --machine";
export const FROM = ON_A_PC ? "-From" : "--from";
export const REF = ON_A_PC ? "-Ref" : "--ref";

export function isAlive(pid: number): boolean {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

export async function waitForPid(pidFile: string): Promise<number> {
  return vi.waitFor(
    () => {
      const line = /^(\d+)\n$/.exec(readFileSync(pidFile, "utf8"));
      if (!line) throw new Error("Installer stand-in has not written its PID yet");
      return Number(line[1]);
    },
    { timeout: ON_A_PC ? 15_000 : 5_000 },
  );
}

export async function removeFolder(folder: string): Promise<void> {
  await vi.waitFor(() => rmSync(folder, { recursive: true, force: true }), {
    timeout: 5_000,
    interval: 100,
  });
}

async function removeFolders(paths: string[]): Promise<void> {
  let firstError: unknown;
  for (const folder of paths) {
    try {
      await removeFolder(folder);
    } catch (error) {
      firstError ??= error;
    }
  }
  if (firstError !== undefined) throw firstError;
}

async function settleRuns(runs: Promise<unknown>[], timeoutMs: number): Promise<void> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  await Promise.race([
    Promise.allSettled(runs),
    new Promise<void>((resolve) => {
      timer = setTimeout(resolve, timeoutMs);
    }),
  ]);
  clearTimeout(timer);
}

export function createInstallerHarness() {
  const folders: string[] = [];
  const activeInstallers: Installer[] = [];
  const activeRuns: Promise<unknown>[] = [];

  const cleanup = async () => {
    const installers = activeInstallers.splice(0);
    const runs = activeRuns.splice(0);
    if (runs.length > 0) {
      for (const each of installers) each.stopAll();
      await new Promise((resolve) => setImmediate(resolve));
      for (const each of installers) each.stopAll();
      await settleRuns(runs, ON_A_PC ? 5_000 : 2_000);
    } else {
      for (const each of installers) each.stopAll();
    }
    await removeFolders(folders.splice(0));
  };

  const installer = (ports: InstallerPorts): Installer => {
    const created = createInstaller(ports);
    const tracked: Installer = {
      ...created,
      run: (options) => {
        const running = created.run(options);
        activeRuns.push(running);
        return running;
      },
      prewarm: (commit) => {
        const running = created.prewarm(commit);
        activeRuns.push(running);
        return running;
      },
    };
    activeInstallers.push(tracked);
    return tracked;
  };

  const tempFolder = (prefix: string): string => {
    const folder = mkdtempSync(join(tmpdir(), prefix));
    folders.push(folder);
    return folder;
  };

  const standIn = ({ lines, code, hold = 0 }: { lines: string[]; code: number; hold?: number }) => {
    const folder = tempFolder("atlas-installer-");
    const pidFile = join(folder, "installer.pid");
    const said = join(folder, "said");
    const printed = join(folder, "lines");
    writeFileSync(printed, lines.map((line) => `${line}\n`).join(""));
    const script = join(folder, ON_A_PC ? "install.ps1" : "install.sh");
    writeFileSync(
      script,
      (ON_A_PC
        ? [
            `[IO.File]::WriteAllText('${pidFile}', "$PID\`n")`,
            `[IO.File]::WriteAllText('${said}', (@("$args", "PATH=$env:PATH", "ATLAS_HOME=$env:ATLAS_HOME", "ATLAS_INSTALL_PARTS=$(if (Test-Path env:ATLAS_INSTALL_PARTS) { $env:ATLAS_INSTALL_PARTS } else { 'unset' })") -join "\`n") + "\`n")`,
            `foreach ($line in [IO.File]::ReadAllLines('${printed}')) { [Console]::Out.WriteLine($line); Start-Sleep -Milliseconds 20 }`,
            `Start-Sleep -Milliseconds ${hold * 1000}`,
            `exit ${code}`,
          ]
        : [
            `printf '%s\\n' "$$" > '${pidFile}'`,
            `printf '%s\\n' "$*" > '${said}'`,
            `printf 'PATH=%s\\nATLAS_HOME=%s\\n' "$PATH" "$ATLAS_HOME" >> '${said}'`,
            `printf 'ATLAS_INSTALL_PARTS=%s\\n' "\${ATLAS_INSTALL_PARTS-unset}" >> '${said}'`,
            `while IFS= read -r line; do printf '%s\\n' "$line"; sleep 0.02; done < '${printed}'`,
            `sleep ${hold}`,
            `exit ${code}`,
          ]
      ).join("\n"),
    );
    return { folder, pidFile, script, said: () => readFileSync(said, "utf8").split("\n") };
  };

  /** An installer on a Mac or Linux running a program the first SIGTERM to its group leaves going,
   * as a Mac's leaves one being started just then; the next one ends it. */
  const missingAProgram = () => {
    const folder = tempFolder("atlas-installer-missed-");
    const pidFile = join(folder, "missed.pid");
    const missed = join(folder, "missed.sh");
    writeFileSync(
      missed,
      [
        "trap 'trap - TERM' TERM",
        `printf '%s\\n' "$$" > '${pidFile}'`,
        "while true; do sleep 0.05; done",
      ].join("\n"),
    );
    const script = join(folder, "install.sh");
    writeFileSync(script, `/bin/bash '${missed}'\nexit 0\n`);
    return { script, pidFile };
  };

  return { installer, tempFolder, standIn, missingAProgram, cleanup };
}
