// Commands that may change this computer, run as the user.
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import { macShell, type MacShell, shellOf, stopTree } from "../../src/main/mac-commands/shell";

// Real processes: through /bin/sh, as CI's Linux runs them (the app uses zsh on a Mac), and
// through PowerShell on Windows, as the app runs them there.
const WINDOWS = process.platform === "win32";
const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-shell-home-")));
const shells: MacShell[] = [];

/** The test's commands in the computer's shell. */
const say = WINDOWS
  ? {
      folder: "(Get-Location).Path",
      user: "$env:ATLAS_TEST_USER",
      text: (words: string) => `Write-Output ${words}`,
      wait: (seconds: number) => `Start-Sleep ${seconds}`,
      madeAndRead: "Set-Content made.txt made; Get-Content made.txt",
      pidTo: (file: string) => `Set-Content -Encoding ascii '${file}' $PID`,
    }
  : {
      folder: "pwd",
      user: 'echo "$ATLAS_TEST_USER"',
      text: (words: string) => `echo ${words}`,
      wait: (seconds: number) => `sleep ${seconds}`,
      madeAndRead: "echo made > made.txt; cat made.txt",
      pidTo: (file: string) => `echo $$ > ${file}`,
    };
/** PowerShell takes a moment to start where sh doesn't. */
const STARTS_SECONDS = WINDOWS ? 5 : 1;
const env = WINDOWS
  ? { ...process.env, ATLAS_TEST_USER: "rowan" }
  : { PATH: "/usr/bin:/bin", ATLAS_TEST_USER: "rowan" };

function shell(): MacShell {
  const made = macShell({
    home,
    env,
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

// The first PowerShell a busy Windows runner starts takes 3 to over 15 s to print anything, the
// next ones under 2 s. The tests time a command, not that first start, so it happens here.
beforeAll(() => {
  if (!WINDOWS) return;
  const { program, args } = shellOf("win32")(
    `${say.folder}; ${say.user}; ${say.madeAndRead}; ${say.text("ready")}; ${say.wait(0)}`,
  );
  spawnSync(program, args, {
    cwd: mkdtempSync(join(tmpdir(), "atlas-shell-first-")),
    env,
    timeout: 80_000,
    windowsHide: true,
  });
}, 90_000);

afterEach(() => {
  for (const each of shells.splice(0)) each.stopAll();
});

/** The process id a command wrote to `file`, once it has. */
function pidIn(file: string): number | undefined {
  try {
    const pid = Number(readFileSync(file, "utf8"));
    return pid > 0 ? pid : undefined;
  } catch {
    return undefined;
  }
}

async function aliveAfterAMoment(pid: number): Promise<boolean> {
  for (let tries = 0; tries < 20; tries += 1) {
    try {
      process.kill(pid, 0);
    } catch {
      return false;
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return true;
}

describe("commands that change the computer", { timeout: 20_000 }, () => {
  it("runs in the home folder with the user's environment and answers what it printed", async () => {
    const { handlers } = shell();

    const ran = await handlers["commands.shell"]({
      command: `${say.folder}; ${say.user}; ${say.madeAndRead}`,
      seconds: 10,
      background: false,
      cwd: null,
    });

    expect(ran).toMatchObject({ exit_code: 0, timed_out: false, job_id: null, running: false });
    expect(printed(ran.output)).toBe(`${home}\nrowan\nmade\n`);
  });

  it("runs in the folder it names, and is stopped when its seconds pass", async () => {
    const { handlers } = shell();
    const folder = realpathSync(mkdtempSync(join(tmpdir(), "atlas-shell-cwd-")));

    const here = await handlers["commands.shell"]({
      command: say.folder,
      seconds: 10,
      background: false,
      cwd: folder,
    });
    const slow = await handlers["commands.shell"]({
      command: `${say.text("started")}; ${say.wait(30)}`,
      seconds: STARTS_SECONDS,
      background: false,
      cwd: null,
    });

    expect(printed(here.output)).toBe(`${folder}\n`);
    const inHome = await handlers["commands.shell"]({
      command: say.folder,
      seconds: 10,
      background: false,
      cwd: "~",
    });
    expect(printed(inHome.output)).toBe(`${home}\n`);
    expect(slow).toMatchObject({ exit_code: null, timed_out: true });
    expect(printed(slow.output)).toBe("started\n");
  });

  it("keeps a background job running, and a check waits for what it is looking for", async () => {
    const { handlers, busy } = shell();

    const started = await handlers["commands.shell"]({
      command: `${say.text("building")}; ${say.wait(1)}; ${say.text("built")}`,
      seconds: 0,
      background: true,
      cwd: null,
    });
    expect(started).toMatchObject({ running: true, exit_code: null });
    expect(started.job_id).toEqual(expect.any(String));
    expect(busy()).toBe(true);

    const checked = await handlers["commands.check"]({
      job_id: started.job_id ?? "",
      seconds: 10,
      pattern: "built",
    });

    // PowerShell writes a line and its end apart, and the check takes the line as it comes.
    expect(printed(checked.output)).toContain("building\nbuilt");
    const ended = await handlers["commands.check"]({
      job_id: started.job_id ?? "",
      seconds: 10,
      pattern: null,
    });
    expect(ended).toMatchObject({ running: false, exit_code: 0 });
    expect(busy()).toBe(false);
  });

  it("returns a background start at its first output, not its seconds", async () => {
    const { handlers } = shell();
    const began = Date.now();

    const started = await handlers["commands.shell"]({
      command: `${say.text("listening")}; ${say.wait(30)}`,
      seconds: 20,
      background: true,
      cwd: null,
    });

    expect(started.running).toBe(true);
    expect(printed(started.output).trimEnd()).toBe("listening");
    expect(Date.now() - began).toBeLessThan(5_000);
  });

  it("kills every command at once when Atlas quits, one in the foreground too", async () => {
    const { handlers, stopAll } = shell();
    const folder = realpathSync(mkdtempSync(join(tmpdir(), "atlas-shell-quit-")));
    void handlers["commands.shell"]({
      command: `${say.pidTo(join(folder, "fore"))}; ${say.wait(30)}`,
      seconds: 60,
      background: false,
      cwd: null,
    });
    await handlers["commands.shell"]({
      command: `${say.pidTo(join(folder, "back"))}; ${say.text("started")}; ${say.wait(30)}`,
      seconds: 10,
      background: true,
      cwd: null,
    });
    const fore = await vi.waitUntil(() => pidIn(join(folder, "fore")), { timeout: 10_000 });
    const back = await vi.waitUntil(() => pidIn(join(folder, "back")), { timeout: 10_000 });

    stopAll();

    expect(await aliveAfterAMoment(fore)).toBe(false);
    expect(await aliveAfterAMoment(back)).toBe(false);
  });

  it("reads a folder relative to home, and refuses one that doesn't exist", async () => {
    const { handlers } = shell();
    mkdirSync(join(home, "Projects", "site"), { recursive: true });

    const relative = await handlers["commands.shell"]({
      command: say.folder,
      seconds: 10,
      background: false,
      cwd: "Projects/site",
    });
    const windowsStyle = await handlers["commands.shell"]({
      command: say.folder,
      seconds: 10,
      background: false,
      cwd: "~\\Projects",
    });

    expect(printed(relative.output)).toBe(`${join(home, "Projects", "site")}\n`);
    expect(printed(windowsStyle.output)).toBe(`${join(home, "Projects")}\n`);
    await expect(
      handlers["commands.shell"]({
        command: say.folder,
        seconds: 10,
        background: false,
        cwd: "~/no-such-folder",
      }),
    ).rejects.toThrow(/doesn't exist/);
  });

  it("stops a background job, and quitting stops every one", async () => {
    const { handlers, busy, stopAll } = shell();
    const one = await handlers["commands.shell"]({
      command: say.wait(30),
      seconds: 0,
      background: true,
      cwd: null,
    });
    await handlers["commands.shell"]({
      command: say.wait(30),
      seconds: 0,
      background: true,
      cwd: null,
    });

    const stopped = await handlers["commands.stop"]({ job_id: one.job_id ?? "" });
    expect(stopped.running).toBe(false);
    expect(busy()).toBe(true);

    stopAll();
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(busy()).toBe(false);
  });

  it("refuses a job this computer doesn't have", async () => {
    const { handlers } = shell();

    await expect(
      handlers["commands.check"]({ job_id: "nope", seconds: 0, pattern: null }),
    ).rejects.toBeInstanceOf(DeviceRefused);
  });
});
