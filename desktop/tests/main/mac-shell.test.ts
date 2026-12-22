// Commands that may change this computer, run as the user.
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { setTimeout as pause } from "node:timers/promises";
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { answerer, DeviceRefused } from "../../src/main/device/asks";
import { sigkill } from "../../src/main/mac-commands/family";
import { macShell, type MacShell, shellOf, stopTree } from "../../src/main/mac-commands/shell";
import { leavesAProgram, missTheGroupOnce, stillRunning } from "./processes";

// Real processes: through /bin/sh, as CI's Linux runs them (the app uses zsh on a Mac), and
// through PowerShell on Windows, as the app runs them there.
const WINDOWS = process.platform === "win32";
let home: string;
const shells: MacShell[] = [];

/** The test's commands in the computer's shell. */
const say = WINDOWS
  ? {
      folder: "(Get-Location).Path",
      user: "$env:ATLAS_TEST_USER",
      text: (words: string) => `Write-Output ${words}`,
      wait: (seconds: number) => `Start-Sleep ${seconds}`,
      madeAndRead: "Set-Content made.txt made; Get-Content made.txt",
      pidTo: (file: string) =>
        `Set-Content -Encoding ascii '${file}.tmp' $PID; Move-Item -LiteralPath '${file}.tmp' '${file}'`,
      waitForFile: (file: string) =>
        `while (-not (Test-Path -LiteralPath '${file}')) { Start-Sleep -Milliseconds 50 }`,
    }
  : {
      folder: "pwd",
      user: 'echo "$ATLAS_TEST_USER"',
      text: (words: string) => `echo ${words}`,
      wait: (seconds: number) => `sleep ${seconds}`,
      madeAndRead: "echo made > made.txt; cat made.txt",
      pidTo: (file: string) => `echo $$ > ${file}.tmp; mv ${file}.tmp ${file}`,
      waitForFile: (file: string) => `while [ ! -f ${file} ]; do sleep 0.05; done`,
    };
const PROCESS_SECONDS = 60;

function shell(): MacShell {
  const made = macShell({
    home,
    env: WINDOWS
      ? { ...process.env, ATLAS_TEST_USER: "rowan" }
      : { PATH: "/usr/bin:/bin", ATLAS_TEST_USER: "rowan" },
    shell: WINDOWS
      ? shellOf("win32")
      : (command) => ({ program: "/bin/sh", args: ["-c", command] }),
    stop: stopTree(process.platform),
  });
  shells.push(made);
  return made;
}

/** What a command printed, its lines ended as on a Mac. */
const printed = (output: string) => output.replaceAll("\r\n", "\n");

beforeEach(() => {
  home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-shell-home-")));
});

afterEach(
  async () => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    const stopping = shells.splice(0);
    for (const each of stopping) each.stopAll();
    // Windows keeps a folder that is a process's working folder until that process has ended,
    // and a killed PowerShell can take seconds to end on a busy runner: the home folder goes
    // after it has.
    await vi.waitFor(
      () => {
        for (const each of stopping) expect(each.busy()).toBe(false);
      },
      { timeout: PROCESS_SECONDS * 1000, interval: 50 },
    );
    // Windows can hold the folder a moment longer, and Bun ignores rm's own retry options.
    await vi.waitFor(() => rmSync(home, { recursive: true, force: true }), {
      timeout: 5_000,
      interval: 100,
    });
  },
  PROCESS_SECONDS * 1000 + 10_000,
);

async function pidWritten(file: string): Promise<number> {
  const until = performance.now() + PROCESS_SECONDS * 1000;
  while (performance.now() < until) {
    const pid = existsSync(file) ? Number(readFileSync(file, "utf8")) : 0;
    if (pid > 0) return pid;
    await pause(50);
  }
  throw new Error(`No process id in ${file} after ${PROCESS_SECONDS} s.`);
}

function expectGone(pid: number) {
  expect(() => process.kill(pid, 0)).toThrow(expect.objectContaining({ code: "ESRCH" }));
}

describe("commands that change the computer", { timeout: 90_000 }, () => {
  it("runs in the home folder with the user's environment and answers what it printed", async () => {
    const { handlers } = shell();

    const ran = await handlers["commands.shell"]({
      command: `${say.folder}; ${say.user}; ${say.madeAndRead}`,
      seconds: PROCESS_SECONDS,
      background: false,
      cwd: null,
    });

    expect(ran).toMatchObject({ exit_code: 0, timed_out: false, job_id: null, running: false });
    expect(printed(ran.output)).toBe(`${home}\nrowan\nmade\n`);
  });

  it("runs in the folder it names", async () => {
    const { handlers } = shell();
    const folder = mkdtempSync(join(home, "cwd-"));

    const here = await handlers["commands.shell"]({
      command: say.folder,
      seconds: PROCESS_SECONDS,
      background: false,
      cwd: folder,
    });
    expect(printed(here.output)).toBe(`${folder}\n`);
    const inHome = await handlers["commands.shell"]({
      command: say.folder,
      seconds: PROCESS_SECONDS,
      background: false,
      cwd: "~",
    });
    expect(printed(inHome.output)).toBe(`${home}\n`);
  });

  it("stops a foreground command when its seconds pass", async () => {
    const { handlers } = shell();
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const ran = handlers["commands.shell"]({
      command: `${say.pidTo("pid")}; ${say.wait(120)}`,
      seconds: 1,
      background: false,
      cwd: null,
    });
    const pid = await pidWritten(join(home, "pid"));
    await vi.advanceTimersByTimeAsync(1_000);

    expect(await ran).toMatchObject({ exit_code: null, timed_out: true, running: false });
    expectGone(pid);
  });

  it("keeps a background job running, and a check waits for what it is looking for", async () => {
    const { handlers, busy } = shell();

    const started = await handlers["commands.shell"]({
      command: `${say.text("building")}; ${say.waitForFile("build")}; ${say.text("built")}; ${say.waitForFile("finish")}`,
      seconds: PROCESS_SECONDS,
      background: true,
      cwd: null,
    });
    expect(started).toMatchObject({ running: true, exit_code: null });
    expect(started.job_id).toEqual(expect.any(String));
    expect(busy()).toBe(true);

    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const checked = handlers["commands.check"]({
      job_id: started.job_id ?? "",
      seconds: PROCESS_SECONDS,
      pattern: "built",
    });

    writeFileSync(join(home, "build"), "");
    const matched = await checked;
    expect(printed(matched.output)).toContain("building\nbuilt");
    expect(matched.running).toBe(true);

    vi.useRealTimers();
    writeFileSync(join(home, "finish"), "");
    const ended = await handlers["commands.check"]({
      job_id: started.job_id ?? "",
      seconds: PROCESS_SECONDS,
      pattern: null,
    });
    expect(ended).toMatchObject({ running: false, exit_code: 0 });
    expect(busy()).toBe(false);
  });

  it("returns a background start at its first output, not its seconds", async () => {
    const { handlers } = shell();
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });

    const started = await handlers["commands.shell"]({
      command: `${say.text("x")}; ${say.waitForFile("finish")}`,
      seconds: 20,
      background: true,
      cwd: null,
    });

    expect(started.running).toBe(true);
    expect(printed(started.output).trimEnd()).toBe("x");
  });

  it("kills every command at once when Atlas quits, one in the foreground too", async () => {
    const { handlers, stopAll } = shell();
    const foreground = handlers["commands.shell"]({
      command: `${say.pidTo("fore")}; ${say.wait(120)}`,
      seconds: 120,
      background: false,
      cwd: null,
    });
    await handlers["commands.shell"]({
      command: `${say.pidTo("back")}; ${say.text("started")}; ${say.wait(120)}`,
      seconds: PROCESS_SECONDS,
      background: true,
      cwd: null,
    });
    const fore = await pidWritten(join(home, "fore"));
    const back = await pidWritten(join(home, "back"));
    expect(process.kill(fore, 0)).toBe(true);
    expect(process.kill(back, 0)).toBe(true);

    stopAll();

    await vi.waitFor(
      () => {
        expectGone(fore);
        expectGone(back);
      },
      { timeout: PROCESS_SECONDS * 1000 },
    );
    await foreground;
  });

  it.skipIf(WINDOWS)("ends a program its first signal missed when Atlas quits", async () => {
    const { handlers, stopAll } = shell();
    const file = join(home, "left");
    const foreground = handlers["commands.shell"]({
      command: leavesAProgram(file),
      seconds: 120,
      background: false,
      cwd: null,
    });
    const left = await pidWritten(file);
    onTestFinished(() => sigkill(left));
    missTheGroupOnce();

    stopAll();

    expect(await stillRunning(left)).toBe(false);
    await foreground;
  });

  it("reads a folder relative to home, and refuses one that doesn't exist", async () => {
    const { handlers } = shell();
    mkdirSync(join(home, "Projects", "site"), { recursive: true });

    const relative = await handlers["commands.shell"]({
      command: say.folder,
      seconds: PROCESS_SECONDS,
      background: false,
      cwd: "Projects/site",
    });
    const windowsStyle = await handlers["commands.shell"]({
      command: say.folder,
      seconds: PROCESS_SECONDS,
      background: false,
      cwd: "~\\Projects",
    });

    expect(printed(relative.output)).toBe(`${join(home, "Projects", "site")}\n`);
    expect(printed(windowsStyle.output)).toBe(`${join(home, "Projects")}\n`);
    await expect(
      handlers["commands.shell"]({
        command: say.folder,
        seconds: PROCESS_SECONDS,
        background: false,
        cwd: "~/no-such-folder",
      }),
    ).rejects.toThrow(/doesn't exist/);
  });

  it("stops a background job, and quitting stops every one", async () => {
    const { handlers, busy, stopAll } = shell();
    const one = await handlers["commands.shell"]({
      command: say.wait(120),
      seconds: 0,
      background: true,
      cwd: null,
    });
    await handlers["commands.shell"]({
      command: say.wait(120),
      seconds: 0,
      background: true,
      cwd: null,
    });

    const stopped = await handlers["commands.stop"]({ job_id: one.job_id ?? "" });
    expect(stopped.running).toBe(false);
    expect(busy()).toBe(true);

    stopAll();
    await vi.waitFor(() => expect(busy()).toBe(false), { timeout: PROCESS_SECONDS * 1000 });
  });

  it("kills a foreground command immediately when aborted", async () => {
    const { handlers } = shell();
    const controller = new AbortController();
    const started = Date.now();
    const running = handlers["commands.shell"](
      {
        command: `${say.pidTo("aborted")}; ${say.wait(120)}`,
        seconds: 120,
        background: false,
        cwd: null,
      },
      controller.signal,
    );
    const pid = await pidWritten(join(home, "aborted"));

    controller.abort();
    const ran = await running;

    expect(Date.now() - started).toBeLessThan(5_000);
    expect(ran).toMatchObject({ exit_code: null, timed_out: false, running: false });
    expectGone(pid);
  });

  it("ends a background check wait immediately when aborted without killing the job", async () => {
    const { handlers, busy } = shell();
    const started = await handlers["commands.shell"]({
      command: `${say.text("running")}; ${say.wait(120)}`,
      seconds: PROCESS_SECONDS,
      background: true,
      cwd: null,
    });
    const controller = new AbortController();
    const begun = Date.now();
    const checking = handlers["commands.check"](
      {
        job_id: started.job_id ?? "",
        seconds: 120,
        pattern: "never-matches",
      },
      controller.signal,
    );

    controller.abort();
    const checked = await checking;

    expect(Date.now() - begun).toBeLessThan(3_000);
    expect(checked.running).toBe(true);
    expect(busy()).toBe(true);
  });

  it("allows commands.stop even when Commands is switched off", async () => {
    const { handlers, busy } = shell();
    const started = await handlers["commands.shell"]({
      command: say.wait(120),
      seconds: 0,
      background: true,
      cwd: null,
    });
    const answer = answerer(() => [], handlers);

    const stopped = await answer({
      type: "ask",
      id: "1",
      method: "commands.stop",
      params: { job_id: started.job_id ?? "" },
    });

    expect(stopped).toMatchObject({ running: false });
    expect(busy()).toBe(false);
  });

  it("refuses a job this computer doesn't have", async () => {
    const { handlers } = shell();

    await expect(
      handlers["commands.check"]({ job_id: "nope", seconds: 0, pattern: null }),
    ).rejects.toBeInstanceOf(DeviceRefused);
  });
});
