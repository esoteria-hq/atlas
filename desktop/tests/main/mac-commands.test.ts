// Commands on this Mac, each run in zsh inside sandbox-exec's box.
import { existsSync, mkdtempSync, readFileSync, realpathSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { boxProfile } from "../../src/main/mac-commands/box";
import { sigkill } from "../../src/main/mac-commands/family";
import {
  macCommands,
  type ProcessRun,
  type ProcessRunOptions,
  runProcess,
} from "../../src/main/mac-commands/run";
import { answerer, DeviceRefused } from "../../src/main/device/asks";
import {
  LEAVES_ITS_SESSION,
  leavesAProgram,
  leavesAProgramApart,
  missTheGroupOnce,
  stillRunning,
} from "./processes";
import { ON_WINDOWS } from "./posix-only";

const HOME = "/Users/dana";
const ATLAS = "/Users/dana/Library/Application Support/Atlas";

interface Ran {
  program: string;
  args: readonly string[];
  options: ProcessRunOptions;
  scratchThere: boolean;
}

function commands(
  reply: Awaited<ReturnType<ProcessRun>> = { output: "hi\n", code: 0, timedOut: false, cut: false },
  { hasSandboxExec = true }: { hasSandboxExec?: boolean } = {},
) {
  const runs: Ran[] = [];
  const scratchRoot = realpathSync(mkdtempSync(join(tmpdir(), "atlas-commands-")));
  const handlers = macCommands({
    home: HOME,
    accountHome: HOME,
    user: "dana",
    atlasFolders: () => [ATLAS],
    scratchRoot,
    hasSandboxExec: () => hasSandboxExec,
    run: async (program, args, options) => {
      runs.push({ program, args, options, scratchThere: existsSync(options.cwd) });
      return reply;
    },
  });
  return { run: handlers["commands.run"], runs };
}

describe("a command on this Mac", () => {
  it.skipIf(ON_WINDOWS)(
    "runs in zsh inside the box, in its own scratch folder, with only a clean environment",
    async () => {
      const { run, runs } = commands();

      const answer = await run({ command: "ls ~/Desktop | head -3", seconds: 30 });

      expect(answer).toEqual({ output: "hi\n", exit_code: 0, timed_out: false, cut: false });
      const ran = runs[0] as Ran;
      expect(ran.program).toBe("/usr/bin/sandbox-exec");
      expect(ran.args[0]).toBe("-p");
      expect(ran.args.slice(2)).toEqual([
        "/bin/zsh",
        "-f",
        "-c",
        'ulimit -H -t "$1" && ulimit -S -t "$1" && shift && eval "$1"',
        "zsh",
        "30",
        "ls ~/Desktop | head -3",
      ]);
      expect(ran.args[1]).toContain(`(subpath "${ran.options.cwd}")`);
      expect(ran.scratchThere).toBe(true);
      expect(ran.options.env).toEqual({
        HOME,
        USER: "dana",
        PATH: "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        TMPDIR: `${ran.options.cwd}/`,
        TMPPREFIX: `${ran.options.cwd}/zsh`,
        LANG: "en_US.UTF-8",
      });
      expect(ran.options.seconds).toBe(30);
      expect(existsSync(ran.options.cwd)).toBe(false);
    },
  );

  it("gives each command a scratch folder of its own", async () => {
    const { run, runs } = commands();

    await run({ command: "true", seconds: 5 });
    await run({ command: "true", seconds: 5 });

    expect(runs[0]?.options.cwd).not.toBe(runs[1]?.options.cwd);
  });

  it("says when it was stopped at its time limit, with no exit code", async () => {
    const { run } = commands({ output: "partial", code: null, timedOut: true, cut: false });

    expect(await run({ command: "find / -name x", seconds: 2 })).toEqual({
      output: "partial",
      exit_code: null,
      timed_out: true,
      cut: false,
    });
  });

  it("runs nothing on a Mac without sandbox-exec", async () => {
    const { run, runs } = commands(undefined, { hasSandboxExec: false });

    const refused = await run({ command: "ls", seconds: 5 }).catch((error: unknown) => error);

    expect(refused).toBeInstanceOf(DeviceRefused);
    expect((refused as DeviceRefused).code).toBe("failed");
    expect(runs).toEqual([]);
  });

  it("is refused when macOS won't set the box up, rather than reading that as the command's output", async () => {
    const { run, runs } = commands({
      output: "sandbox-exec: sandbox_apply: Operation not permitted\n",
      code: 65,
      timedOut: false,
      cut: false,
    });

    const refused = await run({ command: "ls", seconds: 5 }).catch((error: unknown) => error);

    expect((refused as DeviceRefused).code).toBe("failed");
    expect((refused as DeviceRefused).message).toContain("nothing ran");
    expect(existsSync((runs[0] as Ran).options.cwd)).toBe(false);
  });

  it("clears the scratch folder when running fails", async () => {
    const scratchRoot = realpathSync(mkdtempSync(join(tmpdir(), "atlas-commands-")));
    let cwd = "";
    const handlers = macCommands({
      home: HOME,
      accountHome: HOME,
      user: "dana",
      atlasFolders: () => [ATLAS],
      scratchRoot,
      hasSandboxExec: () => true,
      run: async (_program, _args, options) => {
        cwd = options.cwd;
        throw new Error("spawn failed");
      },
    });

    await expect(handlers["commands.run"]({ command: "ls", seconds: 5 })).rejects.toThrow();
    expect(existsSync(cwd)).toBe(false);
  });
});

describe("the switch", () => {
  it("a command is refused while Commands is switched off here, and nothing runs", async () => {
    const { run, runs } = commands();
    const answer = answerer(() => ["mac_files"], { "commands.run": run });

    await expect(
      answer({
        type: "ask",
        id: "1",
        method: "commands.run",
        params: { command: "ls", seconds: 5 },
      }),
    ).rejects.toEqual(
      new DeviceRefused("switched_off", "Commands is switched off on this computer."),
    );
    expect(runs).toEqual([]);
  });

  it("a command runs while Commands is switched on here", async () => {
    const { run } = commands();
    const answer = answerer(() => ["mac_commands"], { "commands.run": run });

    expect(
      await answer({
        type: "ask",
        id: "1",
        method: "commands.run",
        params: { command: "ls", seconds: 5 },
      }),
    ).toEqual({ output: "hi\n", exit_code: 0, timed_out: false, cut: false });
  });
});

function denied(profile: string, operation: string): RegExp[] {
  const rule = new RegExp(`^\\(deny ${operation.replace(/\*/g, "\\*")} \\(regex #"(.*)"\\)\\)$`);
  return profile
    .split("\n")
    .map((line) => rule.exec(line)?.[1])
    .filter((source): source is string => source !== undefined)
    .map((source) => new RegExp(source.replace(/\\"/g, '"')));
}

describe("the box's profile", () => {
  const scratch = "/private/var/folders/xy/T/atlas-commands-1/run-1";
  const profile = boxProfile({ scratch, home: HOME, accountHome: HOME, atlasFolders: [ATLAS] });
  const unreadable = denied(profile, "file-read*");
  const isUnreadable = (path: string) => unreadable.some((rule) => rule.test(path));

  it("lets a command write only into its scratch folder and the null device", () => {
    expect(profile).toContain("(deny file-write*)");
    expect(profile).toContain(
      `(allow file-write* (subpath "${scratch}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))`,
    );
  });

  it("gives a command no network, no Apple Events and no macOS services but names and Spotlight", () => {
    expect(profile).toContain("(deny network*)");
    expect(profile).toContain("(deny appleevent-send)");
    expect(profile).toContain("(deny mach-lookup)");
    expect(profile).toContain(
      '(allow mach-lookup (global-name "com.apple.system.opendirectoryd.libinfo" "com.apple.metadata.mds"))',
    );
  });

  it("keeps where passwords and sign-ins are kept unreadable, however the path is spelled", () => {
    for (const path of [
      "/Users/dana/.ssh",
      "/Users/dana/.ssh/id_ed25519",
      "/Users/dana/.SSH/config",
      "/System/Volumes/Data/Users/dana/Library/Keychains/login.keychain-db",
      "/Users/dana/Library/Application Support/Google/Chrome/Default/Cookies",
      "/Users/dana/.atlas/client.json",
      "/Users/dana/Library/Application Support/Atlas/Local Storage",
      "/Library/Keychains/System.keychain",
      "/Users/dana/Work/site/.env",
      "/Users/dana/Work/site/.env.local",
      "/Users/dana/certs/server.PEM",
      "/Users/dana/old/id_rsa.pub",
    ]) {
      expect(isUnreadable(path), path).toBe(true);
    }
  });

  it("keeps where keys and sign-ins are kept unreadable at any depth: a project's, a copied home's", () => {
    for (const path of [
      "/Users/dana/Documents/old-mac/.aws/credentials",
      "/Users/dana/Documents/project/.ssh/config",
      "/Users/dana/Documents/project/.SSH",
      "/System/Volumes/Data/Users/dana/Documents/old-mac/.Aws/credentials",
      "/Volumes/Backup/Users/dana/.gnupg/pubring.kbx",
      "/Users/dana/Documents/old-mac/.config/gcloud/credentials.db",
      "/Users/dana/Work/site/.docker/config.json",
      "/Users/dana/Work/site/.netrc",
      "/Users/dana/Documents/old-mac/Library/Keychains/login.keychain-db",
      "/Users/dana/Documents/old-mac/Library/Application Support/Google/Chrome/Default/Cookies",
    ]) {
      expect(isUnreadable(path), path).toBe(true);
    }
  });

  it("keeps a project's look-alikes readable, and Docker's folder off-limits at home alone", () => {
    for (const path of [
      "/Users/dana/Work/site/.docker/Dockerfile",
      "/Users/dana/Work/site/.sshrc",
      "/Users/dana/Work/my.aws/notes.md",
      "/Users/dana/Work/aws/credentials.md",
      "/Users/dana/Work/site/.kubeconfig",
      "/Users/dana/Work/site/.config/gcloud-notes.md",
      "/Users/dana/Work/Library/Keychains-notes.md",
    ]) {
      expect(isUnreadable(path), path).toBe(false);
    }
    for (const path of [
      "/Users/dana/.docker/run/docker.sock",
      "/Users/dana/.kube/config",
      "/Users/dana/.azure/msal_token_cache.json",
    ]) {
      expect(isUnreadable(path), path).toBe(true);
    }
  });

  it.each([
    ["the default ~/.atlas", "/Users/dana/.atlas"],
    ["another ATLAS_HOME", "/Users/dana/atlas-profiles/trial"],
  ])("keeps Atlas's Chrome's profile unreadable with %s", (_, atlasHome) => {
    const rules = denied(
      boxProfile({ scratch, home: HOME, accountHome: HOME, atlasFolders: [ATLAS, atlasHome] }),
      "file-read*",
    );
    const cookies = `${atlasHome}/atlas-chrome/tasks/x/browser-profile/Default/Cookies`;

    expect(rules.some((rule) => rule.test(cookies))).toBe(true);
    expect(rules.some((rule) => rule.test("/Users/dana/atlas-profiles/notes.md"))).toBe(false);
  });

  it("leaves the rest of the Mac readable, other apps' data included", () => {
    for (const path of [
      "/Users/dana/Documents/notes.md",
      "/Users/dana/.sshrc",
      "/Users/dana/Work/environment.md",
      "/Users/dana/Library/Group Containers/group.net.whatsapp.WhatsApp.shared/ChatStorage.sqlite",
      "/Users/dana/Library/Messages/chat.db",
      scratch,
    ]) {
      expect(isUnreadable(path), path).toBe(false);
    }
  });

  it("keeps the account's own secrets unreadable when Atlas runs with a stand-in home", () => {
    const standIn = boxProfile({
      scratch,
      home: "/Users/dana/files-home",
      accountHome: HOME,
      atlasFolders: [],
    });
    const rules = denied(standIn, "file-read*");

    for (const path of [
      "/Users/dana/.ssh/config",
      "/Users/dana/.atlas/keys.env",
      "/Users/dana/Library/Keychains/login.keychain-db",
      "/Users/dana/files-home/.ssh/config",
    ]) {
      expect(
        rules.some((rule) => rule.test(path)),
        path,
      ).toBe(true);
    }
  });

  it("quotes a scratch folder's name so it can't end the rule early", () => {
    const odd = boxProfile({
      scratch: '/tmp/a"b\\c',
      home: HOME,
      accountHome: HOME,
      atlasFolders: [],
    });

    expect(odd).toContain('(subpath "/tmp/a\\"b\\\\c")');
  });
});

describe.skipIf(ON_WINDOWS)("running a process", () => {
  afterEach(() => vi.restoreAllMocks());

  const sh = (script: string, seconds = 5, keepBytes = 1024 * 1024, signal?: AbortSignal) =>
    runProcess("/bin/sh", ["-c", script], {
      cwd: tmpdir(),
      env: { PATH: "/usr/bin:/bin" },
      seconds,
      keepBytes,
      ...(signal !== undefined && { signal }),
    });

  it("gives what it printed, its output and errors together, and its exit code", async () => {
    const ran = await sh("echo one; echo two >&2; exit 3");

    expect(ran.output).toContain("one\n");
    expect(ran.output).toContain("two\n");
    expect(ran.code).toBe(3);
    expect(ran.timedOut).toBe(false);
    expect(ran.cut).toBe(false);
  });

  it("stops it and everything it started at its time limit", async () => {
    const marker = join(realpathSync(mkdtempSync(join(tmpdir(), "atlas-run-"))), "late");
    const started = Date.now();

    const ran = await sh(`echo early; (sleep 3; touch ${marker}) & sleep 30`, 1);

    expect(ran.timedOut).toBe(true);
    expect(ran.code).toBeNull();
    expect(ran.output).toBe("early\n");
    expect(Date.now() - started).toBeLessThan(3000);
    await new Promise((resolve) => setTimeout(resolve, 3000));
    expect(existsSync(marker)).toBe(false);
  });

  it("answers once it ends, though something it started still holds its output, and stops that", async () => {
    const started = Date.now();

    const ran = await sh("sleep 30 & echo $!; echo done", 10);

    expect(Date.now() - started).toBeLessThan(3000);
    expect(ran).toMatchObject({ code: 0, timedOut: false });
    expect(ran.output).toContain("done\n");
    expect(await stillRunning(Number(ran.output.split("\n")[0]))).toBe(false);
  });

  it("stops what it started in a session of its own at the time limit, and answers then", async () => {
    const started = Date.now();

    const ran = await sh(LEAVES_ITS_SESSION, 1);

    expect(Date.now() - started).toBeLessThan(4000);
    expect(ran.timedOut).toBe(true);
    expect(await stillRunning(Number(ran.output.trim()))).toBe(false);
  });

  const stoppedAfterStarting = async (command: (file: string) => string) => {
    const file = join(realpathSync(mkdtempSync(join(tmpdir(), "atlas-left-"))), "pid");
    const controller = new AbortController();
    const running = sh(command(file), 60, 1024, controller.signal);
    while (!existsSync(file)) await new Promise((resolve) => setTimeout(resolve, 25));
    const pid = Number(readFileSync(file, "utf8"));
    onTestFinished(() => sigkill(pid));
    return { pid, stop: () => (controller.abort(), running) };
  };

  it("stops a program its first signal missed", async () => {
    const { pid, stop } = await stoppedAfterStarting(leavesAProgram);
    missTheGroupOnce();

    await stop();

    expect(await stillRunning(pid)).toBe(false);
  });

  it("stops a program left in a process group of its own", async () => {
    const { pid, stop } = await stoppedAfterStarting(leavesAProgramApart);

    await stop();

    expect(await stillRunning(pid)).toBe(false);
  });

  it("gives a character that falls where the kept start ends whole", async () => {
    const ran = await sh("printf 'abcd\\303\\251'", 5, 10);

    expect(ran).toMatchObject({ output: "abcdé", cut: false });
  });

  it("kills the process family at once when aborted", async () => {
    const folder = realpathSync(mkdtempSync(join(tmpdir(), "atlas-abort-")));
    const pidFile = join(folder, "pid");
    const controller = new AbortController();
    const started = Date.now();

    const running = sh(
      `echo $$ > ${pidFile}.tmp; mv ${pidFile}.tmp ${pidFile}; sleep 30`,
      30,
      1024 * 1024,
      controller.signal,
    );
    while (!existsSync(pidFile)) await new Promise((resolve) => setTimeout(resolve, 25));
    const { readFileSync } = await import("node:fs");
    const pid = Number(readFileSync(pidFile, "utf8").trim());

    controller.abort();
    const ran = await running;

    expect(Date.now() - started).toBeLessThan(3000);
    expect(ran.code).toBeNull();
    expect(ran.timedOut).toBe(false);
    expect(await stillRunning(pid)).toBe(false);
  });

  it("keeps the start and the end of a long output, the middle left out", async () => {
    const ran = await sh("echo FIRST; yes middle | head -n 100000; echo LAST", 5, 1000);

    expect(ran.cut).toBe(true);
    expect(ran.output.startsWith("FIRST\n")).toBe(true);
    expect(ran.output.endsWith("LAST\n")).toBe(true);
    expect(ran.output).toContain("[… the middle is left out …]");
    expect(Buffer.byteLength(ran.output)).toBeLessThan(1100);
  });
});
