// Setting Atlas up on this computer runs the app's copy of scripts/install.sh with `--no-app
// --machine` (install.ps1 with `-NoApp -Machine` on Windows), follows its step lines, and ends
// done or failed with its exit code (main/self-hosting/installer.ts). A stand-in installer prints
// the real one's lines: a shell script on a Mac or Linux, a PowerShell script on a PC.
import { cpSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterAll, afterEach, describe, expect, it, vi } from "vitest";
import type { SetUp } from "../../src/shared/self-hosting";
import {
  installer as createInstaller,
  type Installer,
  installerCommand,
  installerPath,
  type InstallerPorts,
} from "../../src/main/self-hosting/installer";

const ON_A_PC = process.platform === "win32";
const folders: string[] = [];
const activeInstallers: Installer[] = [];
const activeRuns: Promise<unknown>[] = [];

async function removeFolder(folder: string): Promise<void> {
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

afterEach(async () => {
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
});

function installer(ports: InstallerPorts): Installer {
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
}

function tempFolder(prefix: string): string {
  const folder = mkdtempSync(join(tmpdir(), prefix));
  folders.push(folder);
  return folder;
}

/** A stand-in for this computer's installer (install.sh, or install.ps1 on a PC): it notes its
 * arguments and environment, prints `lines` (each after a beat, as the real one's steps take time),
 * waits `hold` seconds, then exits with `code`. */
function standIn({ lines, code, hold = 0 }: { lines: string[]; code: number; hold?: number }) {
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
}

/** What the app gives the installer: on a PC its own whole environment, which Windows PowerShell
 * needs to start; on a Mac or Linux the login shell's, with a full PATH. */
const GIVEN: Record<string, string | undefined> = ON_A_PC
  ? { ...process.env, ATLAS_HOME: "C:\\Users\\ada\\.atlas" }
  : { PATH: "/home/ada/.local/bin:/usr/bin:/bin", HOME: tmpdir(), ATLAS_HOME: "/home/ada/.atlas" };
const environment = async () => GIVEN;
const PATH_GIVEN = Object.entries(GIVEN).find(([name]) => name.toUpperCase() === "PATH")?.[1];

/** The app's flags in this computer's installer's spelling (`installerCommand`). */
const FLAGS = ON_A_PC ? "-NoApp -Machine" : "--no-app --machine";
const UPDATE = ON_A_PC ? "-Update" : "--update";
const PREWARM_FLAGS = ON_A_PC ? "-Prewarm -Machine" : "--prewarm --machine";
const FROM = ON_A_PC ? "-From" : "--from";
const REF = ON_A_PC ? "-Ref" : "--ref";

const MACHINE_LINES = [
  "step\tuv\tGetting uv 0.11.2",
  "step\tcode\tGetting Atlas's code from https://github.com/esoteria-hq/atlas",
  "note\tAtlas 1a2b3c4",
  "step\tpackages\tInstalling Python and Atlas's packages (the first time takes a few minutes)",
  "step\tprofile\tSetting up your Atlas profile in /home/ada/.atlas",
  "step\tservice\tStarting the engine and keeping it running",
  "note\tThe engine answers on 127.0.0.1:8700.",
  "next\tRun this command again any time to update Atlas; your data stays.",
  "done\thttp://127.0.0.1:8700",
];

describe("setting Atlas up on this computer", () => {
  it("runs the installer with --no-app --machine in the user's environment, and follows each step to done", async () => {
    const fake = standIn({ lines: MACHINE_LINES, code: 0 });
    const seen: SetUp[] = [];
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });
    setUp.onChange((state) => seen.push(state));

    expect(setUp.state()).toEqual({ phase: "idle" });
    const ended = await setUp.run();

    expect(ended).toEqual({ phase: "done" });
    expect(setUp.state()).toEqual({ phase: "done" });
    expect(seen).toEqual([
      { phase: "running", step: null },
      { phase: "running", step: "uv" },
      { phase: "running", step: "code" },
      { phase: "running", step: "packages" },
      { phase: "running", step: "profile" },
      { phase: "running", step: "service" },
      { phase: "done" },
    ]);
    const [args, path, home] = fake.said();
    expect(args).toBe(FLAGS);
    expect(path).toBe(`PATH=${PATH_GIVEN}`);
    expect(home).toBe(`ATLAS_HOME=${GIVEN["ATLAS_HOME"]}`);
  });

  it("follows how many MB a step has downloaded, for that step alone, without logging each count", async () => {
    const fake = standIn({
      lines: [
        "step\tpackages\tInstalling Python and Atlas's packages (the first time takes a few minutes)",
        "progress\tpackages\t17",
        "progress\tpackages\t142",
        "progress\tuv\t3",
        "step\tprofile\tSetting up your Atlas profile in /home/ada/.atlas",
        "done\thttp://127.0.0.1:8700",
      ],
      code: 0,
    });
    const seen: SetUp[] = [];
    const logged: string[] = [];
    const setUp = installer({
      script: () => fake.script,
      environment,
      log: (line) => logged.push(line),
    });
    setUp.onChange((state) => seen.push(state));

    await setUp.run();

    expect(seen).toEqual([
      { phase: "running", step: null },
      { phase: "running", step: "packages" },
      { phase: "running", step: "packages", downloaded: 17 },
      { phase: "running", step: "packages", downloaded: 142 },
      { phase: "running", step: "profile" },
      { phase: "done" },
    ]);
    expect(logged.filter((line) => line.includes("progress"))).toEqual([]);
  });

  it("passes where the code comes from when a developer's run names it", async () => {
    const fake = standIn({ lines: [], code: 0 });
    const setUp = installer({
      script: () => fake.script,
      environment,
      from: "/Users/ada/code/atlas",
      log: () => undefined,
    });

    await setUp.run();

    expect(fake.said()[0]).toBe(`${FLAGS} ${FROM} /Users/ada/code/atlas`);
  });

  it("leaves out where the installer's own steps come from, so the app always runs the steps it carries", async () => {
    const fake = standIn({ lines: [], code: 0 });
    const setUp = installer({
      script: () => fake.script,
      environment: async () => ({
        ...(await environment()),
        ATLAS_INSTALL_PARTS: "https://example.com/install-windows",
      }),
      log: () => undefined,
    });

    await setUp.run();

    expect(fake.said()).toContain("ATLAS_INSTALL_PARTS=unset");
  });

  it("fetches a packaged app's engine at the commit its build was made from, never a tag that can move", async () => {
    const fake = standIn({ lines: [], code: 0 });
    const commit = "0123456789abcdef0123456789abcdef01234567";
    const setUp = installer({
      script: () => fake.script,
      environment,
      releaseCommit: commit,
      log: () => undefined,
    });

    await setUp.run();

    expect(fake.said()[0]).toBe(`${FLAGS} ${REF} ${commit}`);
  });

  it("passes --update when asked to update an existing install", async () => {
    const fake = standIn({ lines: [], code: 0 });
    const commit = "0123456789abcdef0123456789abcdef01234567";
    const setUp = installer({
      script: () => fake.script,
      environment,
      releaseCommit: commit,
      log: () => undefined,
    });

    await setUp.run({ update: true });

    expect(fake.said()[0]).toBe(`${FLAGS} ${UPDATE} ${REF} ${commit}`);
  });

  it("a packaged app whose build stamp is missing or isn't its version's runs nothing and fails, saying so", async () => {
    const fake = standIn({ lines: [], code: 0 });
    const logged: string[] = [];
    const setUp = installer({
      script: () => fake.script,
      environment,
      releaseCommit: null,
      log: (line) => logged.push(line),
    });

    expect(await setUp.run()).toEqual({ phase: "failed", code: null, unstamped: true });
    expect(() => fake.said()).toThrow();
    expect(logged.join("\n")).toContain("doesn't say which commit it was built from");
  });

  it.each([
    [3, "failed\t3\tAtlas needs git, which this computer doesn't have."],
    [5, "failed\t5\tanother Atlas install is running (process 42); try again when it ends."],
    [6, "failed\t6\tcouldn't fetch Atlas's code from https://github.com/esoteria-hq/atlas."],
    [7, "failed\t7\tcouldn't install Atlas's packages."],
    [8, "failed\t8\tthe engine started but didn't answer on 127.0.0.1:8700 within two minutes."],
  ])("ends failed with exit code %i, its words kept for the log", async (code, line) => {
    const fake = standIn({ lines: ["step\tuv\tGetting uv 0.11.2", line], code });
    const logged: string[] = [];
    const setUp = installer({ script: () => fake.script, environment, log: (l) => logged.push(l) });

    expect(await setUp.run()).toEqual({ phase: "failed", code });
    expect(logged.join("\n")).toContain(line);
  });

  it.each([
    "administrator",
    "windows-10-on-arm",
    "not-64-bit",
    "old-powershell",
    "no-user-folder",
  ] as const)(
    "on a PC Atlas can't run on (exit 4), ends failed with the installer's reason: %s",
    async (reason) => {
      const fake = standIn({ lines: [`failed\t4\tthe installer's words\t\t${reason}`], code: 4 });
      const setUp = installer({ script: () => fake.script, environment, log: () => undefined });

      expect(await setUp.run()).toStrictEqual({ phase: "failed", code: 4, reason });
    },
  );

  it.each([
    ["with no reason", "failed\t4\tthis computer isn't one Atlas runs on."],
    ["with a reason the app doesn't know", "failed\t4\tthe installer's words\t\tdocker"],
  ])("an exit 4 %s ends failed with none", async (_, line) => {
    const fake = standIn({ lines: [line], code: 4 });
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });

    expect(await setUp.run()).toStrictEqual({ phase: "failed", code: 4 });
  });

  it("ends done when Atlas runs but its own Chrome didn't start (exit 10), with the installer's words for why", async () => {
    const fake = standIn({
      lines: [
        "step\tchrome\tSetting up Atlas's own Chrome on this computer",
        "failed\t10\tAtlas's Chrome didn't start, so Atlas can't browse the web yet.",
      ],
      code: 10,
    });
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });

    expect(await setUp.run()).toEqual({
      phase: "done",
      browser: {
        says: "Atlas's Chrome didn't start, so Atlas can't browse the web yet.",
        command: null,
      },
    });
  });

  it("on a computer whose AppArmor blocks the Chrome Atlas downloads, carries the command that gets one it allows", async () => {
    const says =
      "Atlas can't browse the web yet: this computer's security settings (AppArmor) stop the Chrome Atlas downloads from using its sandbox, and Atlas never browses without one. Install Google Chrome, which they let use it, with this command:";
    const command =
      "cd /tmp && curl -fLO https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb && sudo apt update && sudo apt install -y ./google-chrome-stable_current_amd64.deb";
    const fake = standIn({ lines: [`failed\t10\t${says}\t${command}`], code: 10 });
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });

    expect(await setUp.run()).toEqual({ phase: "done", browser: { says, command } });
  });

  it("Try again after a failure runs the installer afresh", async () => {
    const failing = standIn({ lines: ["failed\t6\tno code"], code: 6 });
    let script = failing.script;
    const setUp = installer({ script: () => script, environment, log: () => undefined });
    expect(await setUp.run()).toEqual({ phase: "failed", code: 6 });

    script = standIn({ lines: MACHINE_LINES, code: 0 }).script;

    expect(await setUp.run()).toEqual({ phase: "done" });
  });

  it("a second ask while it runs joins the same run, and the app is busy meanwhile", async () => {
    const fake = standIn({ lines: ["step\tuv\tGetting uv"], code: 0, hold: 0.3 });
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });

    const first = setUp.run();
    const second = setUp.run();
    expect(second).toBe(first);
    expect(setUp.busy()).toBe(true);
    await first;
    expect(setUp.busy()).toBe(false);
  });

  it("Atlas stopping it (a quit, an update's overdue stop) ends it failed with no code", async () => {
    const fake = standIn({ lines: ["step\tpackages\tInstalling"], code: 0, hold: 30 });
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });
    const running = setUp.run();
    await new Promise((resolve) => setTimeout(resolve, 200));

    setUp.stopAll();

    expect(await running).toEqual({ phase: "failed", code: null });
  });

  // The installer has exited 0 when the stop comes, while a program it started still holds its
  // output, so the run hasn't ended for the app yet.
  it("a run that finished as Atlas stopped it ends done", async () => {
    const folder = tempFolder("atlas-installer-");
    const finished = join(folder, "finished");
    const script = join(folder, ON_A_PC ? "install.ps1" : "install.sh");
    writeFileSync(
      script,
      ON_A_PC
        ? [
            "$holder = New-Object Diagnostics.ProcessStartInfo 'ping.exe', '-n 3 127.0.0.1'",
            "$holder.UseShellExecute = $false",
            "[Diagnostics.Process]::Start($holder) | Out-Null",
            `Set-Content '${finished}' x`,
            "exit 0",
          ].join("\n")
        : `sleep 2 &\nprintf x > '${finished}'\nexit 0\n`,
    );
    const setUp = installer({ script: () => script, environment, log: () => undefined });
    const running = setUp.run();
    while (!existsSync(finished)) await new Promise((resolve) => setTimeout(resolve, 20));
    await new Promise((resolve) => setTimeout(resolve, 300));

    setUp.stopAll();

    expect(await running).toEqual({ phase: "done" });
  });

  it.skipIf(process.platform === "win32")(
    "an installer whose program isn't on this computer ends failed with no code",
    async () => {
      const setUp = installer({
        platform: "win32",
        script: () => "C:\\nowhere\\install.ps1",
        environment,
        log: () => undefined,
      });

      expect(await setUp.run()).toEqual({ phase: "failed", code: null });
    },
  );

  it("an installer the app couldn't write out ends failed with no code, and the log says why", async () => {
    const logged: string[] = [];
    const setUp = installer({
      script: () => {
        throw new Error("EACCES: permission denied");
      },
      environment,
      log: (line) => logged.push(line),
    });

    expect(await setUp.run()).toEqual({ phase: "failed", code: null });
    expect(logged.join("\n")).toContain("EACCES: permission denied");
    expect(setUp.busy()).toBe(false);
  });
});

describe("prewarming an upcoming engine update in the background", () => {
  const COMMIT_A = "0123456789abcdef0123456789abcdef01234567";
  const COMMIT_B = "fedcba9876543210fedcba9876543210fedcba98";

  async function waitForPid(pidFile: string): Promise<number> {
    return vi.waitFor(
      () => {
        const line = /^(\d+)\n$/.exec(readFileSync(pidFile, "utf8"));
        if (!line) throw new Error("Installer stand-in has not written its PID yet");
        return Number(line[1]);
      },
      { timeout: ON_A_PC ? 15_000 : 5_000 },
    );
  }

  it("runs --prewarm --machine --ref <commit> without setting busy or emitting SetUp changes", async () => {
    const fake = standIn({ lines: ["step\tcode\tFetching", "done\tprewarm"], code: 0, hold: 0.2 });
    const seen: SetUp[] = [];
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });
    setUp.onChange((state) => seen.push(state));

    const running = setUp.prewarm(COMMIT_A);
    expect(setUp.busy()).toBe(false);
    expect(setUp.state()).toEqual({ phase: "idle" });
    await waitForPid(fake.pidFile);
    expect(setUp.busy()).toBe(false);
    await running;

    expect(setUp.busy()).toBe(false);
    expect(setUp.state()).toEqual({ phase: "idle" });
    expect(seen).toEqual([]);
    expect(fake.said()[0]).toBe(`${PREWARM_FLAGS} ${REF} ${COMMIT_A}`);
  });

  it("ignores invalid commit SHAs without running the installer", async () => {
    const script = vi.fn(() => {
      throw new Error("should not be called");
    });
    const setUp = installer({ script, environment, log: () => undefined });

    await setUp.prewarm("");
    await setUp.prewarm("main");
    await setUp.prewarm("0123456789ABCDEF0123456789ABCDEF01234567");
    await setUp.prewarm("0123456789abcdef");

    expect(script).not.toHaveBeenCalled();
  });

  it("deduplicates while prewarming and after a commit has succeeded", async () => {
    const fake = standIn({ lines: [], code: 0, hold: 0.2 });
    let scriptCalls = 0;
    const setUp = installer({
      script: () => {
        scriptCalls += 1;
        return fake.script;
      },
      environment,
      log: () => undefined,
    });

    const first = setUp.prewarm(COMMIT_A);
    const second = setUp.prewarm(COMMIT_A);
    expect(second).toBe(first);
    await first;
    await setUp.prewarm(COMMIT_A);

    expect(scriptCalls).toBe(1);
  });

  it("aborts an older commit's prewarm before starting a newer commit", async () => {
    const firstFake = standIn({ lines: [], code: 0, hold: 30 });
    const secondFake = standIn({ lines: [], code: 0 });
    let current = firstFake.script;
    const setUp = installer({ script: () => current, environment, log: () => undefined });

    const first = setUp.prewarm(COMMIT_A);
    const firstPid = await waitForPid(firstFake.pidFile);
    expect(isAlive(firstPid)).toBe(true);

    current = secondFake.script;
    await setUp.prewarm(COMMIT_B);
    await first;

    expect(isAlive(firstPid)).toBe(false);
    expect(secondFake.said()[0]).toBe(`${PREWARM_FLAGS} ${REF} ${COMMIT_B}`);
  });

  it("is a no-op while a foreground run is active", async () => {
    const fgFake = standIn({ lines: [], code: 0, hold: 0.3 });
    let scriptCalls = 0;
    const setUp = installer({
      script: () => {
        scriptCalls += 1;
        return fgFake.script;
      },
      environment,
      log: () => undefined,
    });

    const fg = setUp.run();
    await setUp.prewarm(COMMIT_A);
    await fg;

    expect(scriptCalls).toBe(1);
  });

  it("is preempted cleanly by a foreground run before the foreground installer starts", async () => {
    const prewarmFake = standIn({ lines: [], code: 0, hold: 30 });
    const fgFake = standIn({ lines: ["done\thttp://127.0.0.1:8700"], code: 0 });
    let current = prewarmFake.script;
    const order: string[] = [];
    const setUp = installer({
      script: () => current,
      environment: async () => {
        if (current === fgFake.script) order.push("fg-env");
        return environment();
      },
      log: () => undefined,
    });

    const prewarmed = setUp.prewarm(COMMIT_A).then(() => {
      order.push("prewarm-exited");
    });
    const prewarmPid = await waitForPid(prewarmFake.pidFile);
    expect(isAlive(prewarmPid)).toBe(true);

    current = fgFake.script;
    const ended = await setUp.run({ update: true });
    await prewarmed;

    expect(ended).toEqual({ phase: "done" });
    expect(isAlive(prewarmPid)).toBe(false);
    expect(order.indexOf("prewarm-exited")).toBeLessThan(order.indexOf("fg-env"));
  });

  it("stopPrewarm and stopAll stop an active prewarm without changing SetUp state", async () => {
    const fakeA = standIn({ lines: [], code: 0, hold: 30 });
    const fakeB = standIn({ lines: [], code: 0, hold: 30 });
    let current = fakeA.script;
    const seen: SetUp[] = [];
    const setUp = installer({ script: () => current, environment, log: () => undefined });
    setUp.onChange((state) => seen.push(state));

    const runA = setUp.prewarm(COMMIT_A);
    const pidA = await waitForPid(fakeA.pidFile);
    setUp.stopPrewarm();
    await runA;
    expect(isAlive(pidA)).toBe(false);

    current = fakeB.script;
    const runB = setUp.prewarm(COMMIT_B);
    const pidB = await waitForPid(fakeB.pidFile);
    setUp.stopAll();
    await runB;
    expect(isAlive(pidB)).toBe(false);

    expect(setUp.state()).toEqual({ phase: "idle" });
    expect(setUp.busy()).toBe(false);
    expect(seen).toEqual([]);
  });

  it("logs a failing prewarm silently without changing SetUp state or blocking future retries", async () => {
    const failing = standIn({ lines: ["failed\t6\tcouldn't fetch"], code: 6 });
    const succeeding = standIn({ lines: [], code: 0 });
    let current = failing.script;
    const logged: string[] = [];
    const seen: SetUp[] = [];
    const setUp = installer({
      script: () => current,
      environment,
      log: (line) => logged.push(line),
    });
    setUp.onChange((state) => seen.push(state));

    await setUp.prewarm(COMMIT_A);
    expect(setUp.state()).toEqual({ phase: "idle" });
    expect(setUp.busy()).toBe(false);
    expect(seen).toEqual([]);
    expect(logged.join("\n")).toContain("exited 6");

    current = succeeding.script;
    await setUp.prewarm(COMMIT_A);
    expect(succeeding.said()[0]).toBe(`${PREWARM_FLAGS} ${REF} ${COMMIT_A}`);
  });
});

describe("the installer's command line on each computer", () => {
  it("on a Mac or Linux, bash runs install.sh with its flags", () => {
    expect(
      installerCommand("darwin", "/Applications/Atlas.app/Contents/Resources/install.sh", {
        ref: "refs/tags/desktop-v0.1.10",
      }),
    ).toEqual({
      program: "/bin/bash",
      args: [
        "/Applications/Atlas.app/Contents/Resources/install.sh",
        "--no-app",
        "--machine",
        "--ref",
        "refs/tags/desktop-v0.1.10",
      ],
    });
    expect(
      installerCommand("darwin", "/Applications/Atlas.app/Contents/Resources/install.sh", {
        update: true,
        ref: "0123456789abcdef0123456789abcdef01234567",
      }),
    ).toEqual({
      program: "/bin/bash",
      args: [
        "/Applications/Atlas.app/Contents/Resources/install.sh",
        "--no-app",
        "--machine",
        "--update",
        "--ref",
        "0123456789abcdef0123456789abcdef01234567",
      ],
    });
    expect(
      installerCommand("linux", "/opt/atlas/install.sh", {
        prewarm: true,
        ref: "0123456789abcdef0123456789abcdef01234567",
      }),
    ).toEqual({
      program: "/bin/bash",
      args: [
        "/opt/atlas/install.sh",
        "--prewarm",
        "--machine",
        "--ref",
        "0123456789abcdef0123456789abcdef01234567",
      ],
    });
  });

  it("on Windows, Windows PowerShell runs install.ps1 with -NoApp -Machine, whatever the PC's policy for scripts", () => {
    const script = "C:\\Users\\ada\\AppData\\Roaming\\Atlas\\install.ps1";
    const base = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script];
    const start = [...base, "-NoApp", "-Machine"];

    expect(installerCommand("win32", script, {})).toEqual({
      program: "powershell.exe",
      args: start,
    });
    expect(installerCommand("win32", script, { from: "C:\\code\\atlas" }).args).toEqual([
      ...start,
      "-From",
      "C:\\code\\atlas",
    ]);
    expect(installerCommand("win32", script, { ref: "refs/tags/desktop-v0.1.10" }).args).toEqual([
      ...start,
      "-Ref",
      "refs/tags/desktop-v0.1.10",
    ]);
    expect(
      installerCommand("win32", script, {
        update: true,
        ref: "0123456789abcdef0123456789abcdef01234567",
      }).args,
    ).toEqual([...start, "-Update", "-Ref", "0123456789abcdef0123456789abcdef01234567"]);
    expect(
      installerCommand("win32", script, {
        prewarm: true,
        ref: "0123456789abcdef0123456789abcdef01234567",
      }).args,
    ).toEqual([
      ...base,
      "-Prewarm",
      "-Machine",
      "-Ref",
      "0123456789abcdef0123456789abcdef01234567",
    ]);
  });
});

describe("the installer the app carries", () => {
  const app = { resources: "/Atlas/resources", appPath: "/code/atlas/desktop" };

  it("is install.ps1 in a packaged Windows app's resources", () => {
    expect(installerPath({ ...app, platform: "win32", packaged: true })).toBe(
      join("/Atlas/resources", "install.ps1"),
    );
  });

  it("is install.sh in a packaged Mac or Linux app's resources", () => {
    for (const platform of ["darwin", "linux"] as const)
      expect(installerPath({ ...app, platform, packaged: true })).toBe(
        join("/Atlas/resources", "install.sh"),
      );
  });

  it("is the repository's in development", () => {
    expect(installerPath({ ...app, platform: "win32", packaged: false })).toBe(
      join("/code/atlas/scripts", "install.ps1"),
    );
    expect(installerPath({ ...app, platform: "darwin", packaged: false })).toBe(
      join("/code/atlas/scripts", "install.sh"),
    );
  });
});

describe.skipIf(ON_A_PC)("the real install.sh in a packaged Mac or Linux app's resources", () => {
  const packaging = join(import.meta.dirname, "../../../scripts/package-desktop.mjs");
  const scripts = dirname(packaging);
  /** A packaged app's resources holding each installer file scripts/package-desktop.mjs gives
   * `builder`'s release, or only install.sh. */
  function resources(builder: "MAC" | "LINUX", only?: "install.sh") {
    const listed = new RegExp(`builder: Platform\\.${builder}, installer: (\\[[^\\]]*\\])`).exec(
      readFileSync(packaging, "utf8"),
    );
    const names: string[] = only ? [only] : JSON.parse(listed?.[1] ?? "[]");
    const folder = tempFolder("atlas-resources-");
    for (const name of names) cpSync(join(scripts, name), join(folder, name), { recursive: true });
    return folder;
  }

  /** Runs the app's copy where `uname` names no system it installs on, so it stops at its first
   * check, before it changes anything; what it said. */
  async function runOn(folder: string, platform: "darwin" | "linux") {
    const bin = tempFolder("atlas-uname-");
    writeFileSync(join(bin, "uname"), "#!/bin/sh\necho Plan9\n", { mode: 0o755 });
    const said: string[] = [];
    const setUp = installer({
      script: () =>
        installerPath({ platform, packaged: true, resources: folder, appPath: "/nowhere" }),
      environment: async () => ({ ...GIVEN, PATH: `${bin}:/usr/bin:/bin` }),
      log: (line) => said.push(line),
      platform,
    });
    return { ended: await setUp.run(), said: said.join("\n") };
  }

  for (const [builder, platform] of [
    ["MAC", "darwin"],
    ["LINUX", "linux"],
  ] as const) {
    it(`a ${platform} release's copy runs with the steps it carries beside it`, async () => {
      const { ended, said } = await runOn(resources(builder), platform);

      expect(ended).toEqual({ phase: "failed", code: 4 });
      expect(said).toContain("Atlas installs on a Mac or on Linux; this is Plan9.");
    });
  }

  it("a copy with no steps beside it says so and ends 6", async () => {
    const folder = resources("MAC", "install.sh");

    const { ended, said } = await runOn(folder, "darwin");

    expect(ended).toEqual({ phase: "failed", code: 6 });
    expect(said).toContain(`couldn't read its own steps from ${folder}/install-unix (common.sh)`);
  });
});

function isAlive(pid: number): boolean {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

describe("cleaning up after each test", () => {
  let left: { folder: string; pid: number } | null = null;

  it("stops an unfinished stand-in installer and deletes its temp folder when a test ends", async () => {
    const fake = standIn({ lines: ["step\tpackages\tInstalling"], code: 0, hold: 30 });
    const setUp = installer({ script: () => fake.script, environment, log: () => undefined });
    void setUp.run();

    const pid = await vi.waitFor(
      () => {
        const line = /^(\d+)\n$/.exec(readFileSync(fake.pidFile, "utf8"));
        if (!line) throw new Error("Installer stand-in has not written its PID yet");
        return Number(line[1]);
      },
      { timeout: ON_A_PC ? 15_000 : 5_000 },
    );
    left = { folder: fake.folder, pid };
    expect(isAlive(pid)).toBe(true);
  });

  afterAll(async () => {
    if (!left) return;
    const { folder, pid } = left;
    left = null;
    try {
      expect(isAlive(pid)).toBe(false);
      expect(existsSync(folder)).toBe(false);
    } finally {
      if (isAlive(pid)) {
        for (const target of ON_A_PC ? [pid] : [-pid, pid]) {
          try {
            process.kill(target, "SIGKILL");
            break;
          } catch {
            continue;
          }
        }
      }
      await removeFolder(folder).catch(() => undefined);
    }
  });
});
