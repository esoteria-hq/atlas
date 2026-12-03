// Commands that may change this computer, run as the user: in the foreground until they end or
// their seconds pass, or in the background as a job Atlas checks and stops; running jobs keep an
// update from installing, and quitting stops them (.scratch/mac-run-and-change/issues/02).
import { mkdirSync, mkdtempSync, readFileSync, realpathSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import { macShell, type MacShell } from "../../src/main/mac-commands/shell";

// Real processes through /bin/sh, as CI's Linux runs them; the app uses zsh or PowerShell.
const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-shell-home-")));
const shells: MacShell[] = [];

function shell(): MacShell {
  const made = macShell({
    home,
    env: { PATH: "/usr/bin:/bin", ATLAS_TEST_USER: "rowan" },
    shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
  });
  shells.push(made);
  return made;
}

afterEach(() => {
  for (const each of shells.splice(0)) each.stopAll();
});

/** Whether process `pid` is still alive, given a moment to go. */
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
      command: 'pwd; echo "$ATLAS_TEST_USER"; echo made > made.txt; cat made.txt',
      seconds: 10,
      background: false,
      cwd: null,
    });

    expect(ran).toMatchObject({ exit_code: 0, timed_out: false, job_id: null, running: false });
    expect(ran.output).toBe(`${home}\nrowan\nmade\n`);
  });

  it("runs in the folder it names, and is stopped when its seconds pass", async () => {
    const { handlers } = shell();
    const folder = realpathSync(mkdtempSync(join(tmpdir(), "atlas-shell-cwd-")));

    const here = await handlers["commands.shell"]({
      command: "pwd",
      seconds: 10,
      background: false,
      cwd: folder,
    });
    const slow = await handlers["commands.shell"]({
      command: "echo started; sleep 30",
      seconds: 1,
      background: false,
      cwd: null,
    });

    expect(here.output).toBe(`${folder}\n`);
    const inHome = await handlers["commands.shell"]({
      command: "pwd",
      seconds: 10,
      background: false,
      cwd: "~",
    });
    expect(inHome.output).toBe(`${home}\n`);
    expect(slow).toMatchObject({ output: "started\n", exit_code: null, timed_out: true });
  });

  it("keeps a background job running, and a check waits for what it is looking for", async () => {
    const { handlers, busy } = shell();

    const started = await handlers["commands.shell"]({
      command: "echo building; sleep 1; echo built",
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

    expect(checked.output).toContain("building\nbuilt\n");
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
      command: "echo listening; sleep 30",
      seconds: 20,
      background: true,
      cwd: null,
    });

    expect(started).toMatchObject({ running: true, output: "listening\n" });
    expect(Date.now() - began).toBeLessThan(5_000);
  });

  it("kills every command at once when Atlas quits, one in the foreground too", async () => {
    const { handlers, stopAll } = shell();
    const folder = realpathSync(mkdtempSync(join(tmpdir(), "atlas-shell-quit-")));
    void handlers["commands.shell"]({
      command: `echo $$ > ${folder}/fore; sleep 30`,
      seconds: 60,
      background: false,
      cwd: null,
    });
    await handlers["commands.shell"]({
      command: `echo $$ > ${folder}/back; sleep 30`,
      seconds: 5,
      background: true,
      cwd: null,
    });
    await new Promise((resolve) => setTimeout(resolve, 300));
    const fore = Number(readFileSync(join(folder, "fore"), "utf8"));
    const back = Number(readFileSync(join(folder, "back"), "utf8"));

    // Nothing awaited: the app exits right after.
    stopAll();

    expect(await aliveAfterAMoment(fore)).toBe(false);
    expect(await aliveAfterAMoment(back)).toBe(false);
  });

  it("reads a folder relative to home, and refuses one that doesn't exist", async () => {
    const { handlers } = shell();
    mkdirSync(join(home, "Projects", "site"), { recursive: true });

    const relative = await handlers["commands.shell"]({
      command: "pwd",
      seconds: 10,
      background: false,
      cwd: "Projects/site",
    });
    const windowsStyle = await handlers["commands.shell"]({
      command: "pwd",
      seconds: 10,
      background: false,
      cwd: "~\\Projects",
    });

    expect(relative.output).toBe(`${join(home, "Projects", "site")}\n`);
    expect(windowsStyle.output).toBe(`${join(home, "Projects")}\n`);
    await expect(
      handlers["commands.shell"]({
        command: "pwd",
        seconds: 10,
        background: false,
        cwd: "~/no-such-folder",
      }),
    ).rejects.toThrow(/doesn't exist/);
  });

  it("stops a background job, and quitting stops every one", async () => {
    const { handlers, busy, stopAll } = shell();
    const one = await handlers["commands.shell"]({
      command: "sleep 30",
      seconds: 0,
      background: true,
      cwd: null,
    });
    await handlers["commands.shell"]({
      command: "sleep 30",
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
