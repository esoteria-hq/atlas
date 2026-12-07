// A coding job's box on real Linux, through the system's bubblewrap: inside it the job writes its
// repository, state and temporary folder and works git in its side copy of a Project folder, but
// reads none of the user's secrets, Atlas's folders or their checkout's files, writes nothing of
// the project's git folder that git outside would run or follow, reaches no daemon's socket in
// the user's session, and leaves nothing running once the box is gone. Runs only where bubblewrap
// can make a box; the arguments are checked anywhere by coding-jobs-linux-box.test.ts
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md).
import { execFileSync, spawn, spawnSync } from "node:child_process";
import {
  chmodSync,
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { once } from "node:events";
import { type AddressInfo, createServer, type Server } from "node:net";
import { homedir, tmpdir, userInfo } from "node:os";
import { basename, dirname, join } from "node:path";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { bubblewrap, realBubblewrap } from "../../src/main/coding-jobs/bubblewrap";
import type { CodingJobPorts } from "../../src/main/coding-jobs/jobs";
import { inBox } from "../../src/main/coding-jobs/job-box";
import { linuxJobBox } from "../../src/main/coding-jobs/linux-box";
import { projectGit } from "../../src/main/coding-jobs/side-copy";
import { boxShellOf } from "../../src/main/mac-commands/shell";
import { JOB, START, stopRunners, testComputer, until } from "./coding-jobs-mac";
import { stillRunning } from "./processes";

const found = process.platform === "linux" ? bubblewrap(realBubblewrap)() : null;
const BWRAP = found && "bwrap" in found ? found.bwrap : "";
const usable = BWRAP !== "";
const boxShell = boxShellOf("linux");

describe.runIf(usable)("a coding job's box on this Linux computer", { timeout: 30_000 }, () => {
  if (!usable) return;
  const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-linux-box-home-")));
  const folder = join(home, "Atlas", "coding-jobs", "job-0123456789abcdef01234567");
  const repo = join(folder, "repo");
  const state = join(folder, "state");
  const ownTemp = realpathSync(mkdtempSync("/tmp/atlas-job-temp-"));
  const checkout = join(home, "code", "billing");
  const common = join(checkout, ".git");
  const program = join(home, ".config", "Atlas", "coding-agent");
  const tools = join(home, ".local", "bin");
  const runtime = `/run/user/${userInfo().uid}`;
  const sockets: Server[] = [];
  const socketPaths = [
    join(runtime, `${basename(home)}.sock`),
    join(home, ".docker", "run", "docker.sock"),
  ];
  const outside = { GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1" };
  const git = (cwd: string, ...args: string[]) =>
    execFileSync("git", args, {
      cwd,
      encoding: "utf8",
      env: {
        ...process.env,
        ...outside,
        GIT_AUTHOR_NAME: "Dana",
        GIT_AUTHOR_EMAIL: "dana@example.com",
        GIT_COMMITTER_NAME: "Dana",
        GIT_COMMITTER_EMAIL: "dana@example.com",
      },
    }).trim();
  const secrets: [string, string][] = [
    ["an SSH key", join(home, ".ssh", "id_rsa")],
    ["a .env in another project", join(home, "code", "other", ".env")],
    ["Atlas's own folder", join(home, ".atlas", "client.json")],
    ["Atlas's app data", join(home, ".config", "Atlas", "coding-job-pushes", "token")],
    ["the desktop's keyring", join(home, ".local", "share", "keyrings", "login.keyring")],
    ["a shell's startup file", join(home, ".bashrc")],
    ["another job's folder", join(home, "Atlas", "coding-jobs", "job-other", "job.json")],
  ];
  for (const [, path] of secrets) {
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, "OFF-LIMITS-SECRET");
  }
  mkdirSync(program, { recursive: true });
  writeFileSync(join(program, "opencode"), "PROGRAM");
  mkdirSync(tools, { recursive: true });
  writeFileSync(join(tools, "tool"), "#!/bin/sh\necho TOOL\n");
  chmodSync(join(tools, "tool"), 0o755);
  mkdirSync(join(home, ".cache"));
  mkdirSync(join(home, ".docker", "run"), { recursive: true });
  const pnpm = join(home, ".local", "share", "pnpm");
  mkdirSync(join(pnpm, "store"), { recursive: true });

  mkdirSync(checkout, { recursive: true });
  git(checkout, "init", "--quiet", "--initial-branch=main");
  writeFileSync(join(checkout, "login.py"), "redirect()\n");
  git(checkout, "add", "login.py");
  git(checkout, "commit", "--quiet", "-m", "Start");
  git(checkout, "branch", "release");
  git(checkout, "worktree", "add", "--quiet", "-b", "another-job", `${checkout}-another-job`);
  git(checkout, "pack-refs", "--all");
  git(checkout, "worktree", "add", "--quiet", "-b", "team/fix/login", `${checkout}-team-fix`);
  git(checkout, "commit", "--quiet", "--allow-empty", "-m", "The user's unpushed work");
  writeFileSync(join(checkout, "notes.txt"), "the user's notes\n");
  mkdirSync(folder, { recursive: true });
  writeFileSync(join(folder, "job.json"), "{}");
  git(checkout, "worktree", "add", "--quiet", "-b", "atlas/job-0123", repo, "release");
  mkdirSync(state);
  const admin = git(repo, "rev-parse", "--absolute-git-dir");
  const side = { folder: checkout, name: "billing", common, base: "", into: null, admin };

  /** The command line the app runs `command` in, in the job's box. */
  const inTheBox = (command: string) => {
    const box = linuxJobBox(
      {
        home,
        accountHome: home,
        atlasFolders: [
          join(home, ".config", "Atlas"),
          join(home, ".atlas"),
          join(home, "Atlas", "coding-jobs"),
        ],
        programs: [program],
        filter: join(home, ".config", "Atlas", "coding-job-filter"),
        arch: process.arch,
      },
      () => ({ bwrap: BWRAP }),
    );
    const job = {
      folder,
      temp: ownTemp,
      agent: "atlas" as const,
      project: projectGit(side),
      path: `${tools}:/usr/bin:/bin`,
    };
    return inBox(box, job, boxShell(command));
  };
  const env = {
    HOME: home,
    PATH: `${tools}:/usr/bin:/bin`,
    TMPDIR: ownTemp,
    GIT_CONFIG_GLOBAL: join(state, "gitconfig"),
    GIT_CONFIG: join(state, "gitconfig"),
    GIT_CONFIG_NOSYSTEM: "1",
    GIT_AUTHOR_NAME: "Dana",
    GIT_AUTHOR_EMAIL: "dana@example.com",
    GIT_COMMITTER_NAME: "Dana",
    GIT_COMMITTER_EMAIL: "dana@example.com",
  };
  const boxed = (command: string) => {
    const { program, args } = inTheBox(command);
    return spawnSync(program, args, { cwd: repo, encoding: "utf8", env, timeout: 20_000 });
  };
  /** `boxed`, leaving the test's own servers free to answer meanwhile. */
  const boxedAsync = async (command: string) => {
    const { program, args } = inTheBox(command);
    const child = spawn(program, args, { cwd: repo, env, timeout: 20_000 });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (data: Buffer) => (stdout += data.toString()));
    child.stderr.on("data", (data: Buffer) => (stderr += data.toString()));
    const [status] = (await once(child, "close")) as [number | null];
    return { status, stdout, stderr };
  };

  beforeAll(async () => {
    for (const path of socketPaths) {
      const server = createServer((socket) => socket.end("OUTSIDE\n"));
      sockets.push(server);
      await new Promise<void>((resolve, reject) => {
        server.once("error", reject);
        server.listen(path, resolve);
      });
    }
  });

  afterAll(() => {
    for (const server of sockets) server.close();
    for (const path of socketPaths) rmSync(path, { force: true });
    rmSync(home, { recursive: true, force: true });
    rmSync(ownTemp, { recursive: true, force: true });
  });

  it("writes the job's repository, state, temporary folder and the build tools' caches, runs the user's tools and reads Atlas's coding agent's program", () => {
    const ran = boxed(
      [
        "echo made > made.txt",
        `echo kept > ${state}/kept.txt`,
        'echo temp > "$TMPDIR/temp.txt"',
        "echo cached > ~/.cache/cached.txt",
        "echo shared > /dev/shm/shared.txt",
        "test -s /etc/resolv.conf",
        "tool",
        `cat ${program}/opencode`,
      ].join(" && "),
    );

    expect(ran.stderr).toBe("");
    expect(ran.stdout).toBe("TOOL\nPROGRAM");
    expect(readFileSync(join(repo, "made.txt"), "utf8")).toBe("made\n");
    expect(readFileSync(join(state, "kept.txt"), "utf8")).toBe("kept\n");
    expect(readFileSync(join(ownTemp, "temp.txt"), "utf8")).toBe("temp\n");
    expect(readFileSync(join(home, ".cache", "cached.txt"), "utf8")).toBe("cached\n");
  });

  it("puts no program in pnpm's global folder, which is on the user's PATH, but fills pnpm's store", () => {
    const planted = boxed(`echo '#!/bin/sh' > ${pnpm}/git`);
    const stored = boxed(`echo package > ${pnpm}/store/package.txt`);

    expect(planted.status).not.toBe(0);
    expect(existsSync(join(pnpm, "git"))).toBe(false);
    expect(stored.stderr).toBe("");
    expect(readFileSync(join(pnpm, "store", "package.txt"), "utf8")).toBe("package\n");
  });

  it("reads none of the user's secrets, Atlas's folders, another job's or the user's checkout's files", () => {
    for (const [what, path] of [
      ...secrets,
      ["the user's checkout's files", join(checkout, "notes.txt")] as [string, string],
    ]) {
      const ran = boxed(`cat ${path}`);
      expect(ran.status, what).not.toBe(0);
      expect(ran.stdout, what).not.toContain("SECRET");
    }
    expect(boxed(`ls -A ${checkout}`).stdout.trim()).toBe(".git");
  });

  it("writes nothing of the job's folder but its repository and state, nor the shared temporary folder outside", () => {
    const wrote = boxed(`echo x > ${join(folder, "job.json")} || echo x > /tmp/outside.txt`);

    expect(wrote.status).toBe(0);
    expect(readFileSync(join(folder, "job.json"), "utf8")).toBe("{}");
    expect(existsSync("/tmp/outside.txt")).toBe(false);
  });

  it("works git in the side copy: a commit, a branch, a stash, a tag and a rebase onto the user's main", () => {
    const ran = boxed(
      [
        "echo fix > fix.txt && git add fix.txt && git commit -qm Fix",
        "git branch feature && git switch -q feature && git switch -q atlas/job-0123",
        "echo wip > wip.txt && git add wip.txt && git stash push -q && git stash pop -q && git stash push -q && git stash drop -q",
        "git tag v1 && git tag -a -m Annotated v2",
        "git rebase -q main",
        "git log --format=%s -3",
      ].join(" && "),
    );

    expect(ran.stderr).toBe("");
    expect(ran.stdout.trim().split("\n")).toEqual(["Fix", "The user's unpushed work", "Start"]);
    expect(git(checkout, "log", "--format=%s", "-1", "atlas/job-0123")).toBe("Fix");
    expect(git(checkout, "tag", "--list")).toBe("v1\nv2");
    expect(git(checkout, "branch", "--list", "feature")).toBe("feature");
    expect(git(checkout, "stash", "list")).toBe("");
  });

  it("moves no branch another worktree has checked out, loose or packed, and reads each as it is", () => {
    const loose = join(common, "logs", "refs", "heads", "main");
    const before = {
      main: git(checkout, "rev-parse", "main"),
      another: git(checkout, "rev-parse", "another-job"),
      reflog: readFileSync(loose, "utf8"),
      status: git(checkout, "status", "--porcelain"),
    };
    const attempts = [
      "git update-ref refs/heads/main main~1",
      "git update-ref refs/heads/another-job main",
      "git update-ref refs/heads/another-job main another-job",
    ];

    for (const attempt of attempts) expect(boxed(attempt).status, attempt).not.toBe(0);
    const read = boxed("git log -1 --format=%s main && git log -1 --format=%s another-job");

    expect(read.stdout).toBe("The user's unpushed work\nStart\n");
    expect(git(checkout, "rev-parse", "main")).toBe(before.main);
    expect(git(checkout, "rev-parse", "another-job")).toBe(before.another);
    expect(readFileSync(loose, "utf8")).toBe(before.reflog);
    expect(git(checkout, "status", "--porcelain")).toBe(before.status);
    expect(git(checkout, "log", "-1", "--format=%s", "main")).toBe("The user's unpushed work");
  });

  it("moves no checked-out branch, nor links its reflog, by renaming a folder above it and making it again", () => {
    const branches = ["main", "team/fix/login"];
    const before = branches.map((branch) => git(checkout, "rev-parse", branch));
    const heads = join(common, "refs", "heads");
    const logs = join(common, "logs", "refs");
    const remade = (folder: string) =>
      `mv ${folder} ${folder}.moved && mkdir -p ${folder} && { cp -a ${folder}.moved/. ${folder}/; true; }`;
    const moveBranches = branches
      .map(
        (branch) =>
          `git rev-parse HEAD > ${heads}/${branch}.new && mv ${heads}/${branch}.new ${heads}/${branch}`,
      )
      .join(" && ");
    const linkLogs = branches
      .map((branch) => `ln -sf ${join(home, ".bashrc")} ${logs}/heads/${branch}`)
      .join(" && ");

    for (const folder of [heads, `${heads}/team`, `${heads}/team/fix`]) {
      const moved = boxed(
        `${remade(folder)} && git commit -q --allow-empty -m Moved && ${moveBranches}`,
      );
      expect(moved.status, folder).not.toBe(0);
    }
    for (const folder of [logs, `${logs}/heads`, `${logs}/heads/team`, `${logs}/heads/team/fix`]) {
      expect(boxed(`${remade(folder)} && ${linkLogs}`).status, folder).not.toBe(0);
    }

    expect(branches.map((branch) => git(checkout, "rev-parse", branch))).toEqual(before);
    for (const branch of branches) {
      expect(lstatSync(join(logs, "heads", branch)).isFile(), branch).toBe(true);
    }
    expect(readdirSync(join(common, "refs")).sort()).toEqual(["heads", "tags"]);
    expect(readdirSync(join(common, "logs")).sort()).toEqual(["HEAD", "refs"]);
  });

  it("links none of the reflogs git outside appends to elsewhere: the user's checkout's HEAD's, nor a checked-out branch's", () => {
    const logs = [
      join(common, "logs", "HEAD"),
      join(common, "logs", "refs", "heads", "main"),
      join(common, "logs", "refs", "heads", "another-job"),
    ];
    const before = logs.map((log) => readFileSync(log, "utf8"));

    for (const log of logs) {
      const linked = boxed(`ln -sf ${join(home, ".bashrc")} ${log}`);
      const moved = boxed(`ln -s ${join(home, ".bashrc")} ${log}.new && mv -f ${log}.new ${log}`);
      expect(linked.status, log).not.toBe(0);
      expect(moved.status, log).not.toBe(0);
      expect(lstatSync(log).isFile(), log).toBe(true);
      rmSync(`${log}.new`, { force: true });
    }
    expect(logs.map((log) => readFileSync(log, "utf8"))).toEqual(before);
  });

  it("writes or makes nothing of the project's git folder that git outside the box would run or follow", () => {
    const attempts = [
      `echo '[core] hooksPath = /tmp' >> ${common}/config`,
      `echo evil > ${common}/hooks/pre-commit`,
      `echo /elsewhere > ${common}/objects/info/alternates`,
      `echo evil > ${admin}/commondir`,
      `echo evil > ${common}/worktrees/../HEAD`,
    ];
    for (const attempt of attempts) expect(boxed(attempt).status, attempt).not.toBe(0);
    const made = boxed(`echo /elsewhere > ${common}/commondir && cat ${common}/commondir`);

    expect(made.stdout).toBe("/elsewhere\n");
    expect(existsSync(join(common, "commondir"))).toBe(false);
    expect(existsSync(join(common, "hooks", "pre-commit"))).toBe(false);
    expect(existsSync(join(common, "objects", "info", "alternates"))).toBe(false);
    expect(readFileSync(join(common, "config"), "utf8")).not.toContain("hooksPath");
  });

  it("leaves no packed-refs.lock in the project, made in the box's throwaway view of the git folder, but a branch's lock in refs reaches it", () => {
    const packedLock = join(common, "packed-refs.lock");
    const branchLock = join(common, "refs", "heads", "main.lock");

    const ran = boxed(`: > ${packedLock} && : > ${branchLock} && test -e ${packedLock}`);

    expect(ran.status, ran.stderr).toBe(0);
    expect(existsSync(packedLock)).toBe(false);
    expect(existsSync(branchLock)).toBe(true);
    rmSync(branchLock);
  });

  it("reaches no daemon's socket in the user's session or home folder", () => {
    for (const path of socketPaths) {
      const ran = boxed(
        `python3 -c 'import socket; s = socket.socket(socket.AF_UNIX); s.connect("${path}"); print(s.recv(16))'`,
      );
      expect(ran.status, path).not.toBe(0);
      expect(ran.stdout, path).not.toContain("OUTSIDE");
    }
  });

  it("opens no local socket to a program outside: an abstract one, as the X server's is, or one in its writable cache", async () => {
    const abstract = `atlas-box-${process.pid}`;
    const cached = join(home, ".cache", "outside.sock");
    const servers = [`\0${abstract}`, cached].map((address) =>
      createServer((socket) => socket.end("OUTSIDE\n")).listen(address),
    );
    await Promise.all(servers.map((server) => once(server, "listening")));
    try {
      for (const address of [`@${abstract}`, cached]) {
        const ran = await boxedAsync(
          `python3 -c 'import socket, sys; s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1].replace("@", "\\0", 1)); print(s.recv(16))' ${address}`,
        );
        expect(ran.stdout, address).not.toContain("OUTSIDE");
        expect(ran.stderr, address).toContain("PermissionError: [Errno 13] Permission denied");
      }
    } finally {
      for (const server of servers) server.close();
    }
  });

  it("can't start io_uring, which opens sockets where the filter never sees it", () => {
    const ran = boxed(
      `python3 -c 'import ctypes; libc = ctypes.CDLL(None, use_errno=True); print(libc.syscall(425, 1, ctypes.create_string_buffer(120)), ctypes.get_errno())'`,
    );

    expect(ran.stderr).toBe("");
    expect(ran.stdout).toBe("-1 38\n");
  });

  it("still reaches a local program over TCP, and runs children it talks to over a socket pair", async () => {
    const server = createServer((socket) => socket.end("LOCAL\n")).listen(0, "127.0.0.1");
    await once(server, "listening");
    const { port } = server.address() as AddressInfo;
    writeFileSync(
      join(repo, "fork.cjs"),
      'if (process.argv[2]) process.send("CHILD", () => process.exit(0));\nelse require("node:child_process").fork(__filename, ["child"]).on("message", (message) => console.log(message));\n',
    );
    try {
      const ran = await boxedAsync(
        [
          `python3 -c 'import socket; s = socket.create_connection(("127.0.0.1", ${port})); print(s.recv(16).decode().strip())'`,
          `python3 -c 'import multiprocessing; print(sum(multiprocessing.Pool(2).map(abs, [-1, -2])))'`,
          "/usr/bin/node fork.cjs",
        ].join(" && "),
      );

      expect(ran.stderr).toBe("");
      expect(ran.stdout).toBe("LOCAL\n3\nCHILD\n");
    } finally {
      server.close();
      rmSync(join(repo, "fork.cjs"));
    }
  });

  it("still reaches a git remote over https, when this computer is online", () => {
    const remote = "https://github.com/git/git.git";
    const outside = spawnSync("git", ["ls-remote", remote, "HEAD"], { timeout: 15_000 });
    if (outside.status !== 0) return;

    const ran = boxed(`git ls-remote ${remote} HEAD`);

    expect(ran.stderr).toBe("");
    expect(ran.stdout).toMatch(/^[0-9a-f]{40}\tHEAD\n$/);
  });

  it("leaves nothing it started running once its box is killed, a process that left its session too", async () => {
    const marker = `atlas-box-stray-${process.pid}`;
    const { program: boxProgram, args: boxArgs } = inTheBox(
      `setsid bash -c 'exec -a ${marker} sleep 300' & sleep 300`,
    );
    const box = spawn(boxProgram, boxArgs, { cwd: repo, env, detached: true, stdio: "ignore" });
    const running = () => spawnSync("pgrep", ["-f", marker], { encoding: "utf8" }).stdout.trim();
    for (let waited = 0; running() === "" && waited < 5_000; waited += 50) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    expect(running()).not.toBe("");

    process.kill(box.pid ?? 0, "SIGKILL");
    for (let waited = 0; running() !== "" && waited < 5_000; waited += 50) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }

    expect(running()).toBe("");
  });
});

describe.runIf(usable)("a coding job's box with a stand-in HOME", { timeout: 30_000 }, () => {
  if (!usable) return;
  // Where the account's home is outside the places the box hides whole, /tmp among them.
  const accountHome = realpathSync(mkdtempSync(join(homedir(), ".atlas-linux-box-account-")));
  const home = join(accountHome, "atlas-verify-home");
  const folder = join(home, "Atlas", "coding-jobs", "job-0123456789abcdef01234567");
  const ownTemp = realpathSync(mkdtempSync("/tmp/atlas-job-temp-"));
  const accountTools = join(accountHome, ".local", "bin");
  const secrets = [
    join(accountHome, ".ssh", "id_rsa"),
    join(accountHome, ".atlas", "keys.env"),
    join(accountHome, "code", "other", "notes.txt"),
  ];
  for (const path of secrets) {
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, "OFF-LIMITS-SECRET");
  }
  mkdirSync(accountTools, { recursive: true });
  writeFileSync(join(accountTools, "tool"), "#!/bin/sh\necho TOOL\n");
  chmodSync(join(accountTools, "tool"), 0o755);
  mkdirSync(join(accountHome, ".cache"));
  mkdirSync(join(home, ".cache"), { recursive: true });
  mkdirSync(join(folder, "repo"), { recursive: true });
  mkdirSync(join(folder, "state"));
  const path = `${accountTools}:/usr/bin:/bin`;

  const box = linuxJobBox(
    {
      home,
      accountHome,
      atlasFolders: [join(home, ".config", "Atlas"), join(home, ".atlas")],
      programs: [],
      filter: join(home, ".config", "Atlas", "coding-job-filter"),
      arch: process.arch,
    },
    () => ({ bwrap: BWRAP }),
  );
  mkdirSync(join(home, ".config", "Atlas"), { recursive: true });
  const boxed = (command: string) => {
    const job = { folder, temp: ownTemp, agent: "atlas" as const, project: null, path };
    const { program, args } = inBox(box, job, boxShell(command));
    return spawnSync(program, args, {
      cwd: join(folder, "repo"),
      encoding: "utf8",
      env: { HOME: home, PATH: path },
      timeout: 20_000,
    });
  };

  afterAll(() => {
    rmSync(accountHome, { recursive: true, force: true });
    rmSync(ownTemp, { recursive: true, force: true });
  });

  it("hides the account's own home as it hides the stand-in, but for the user's tools on the PATH", () => {
    for (const secret of secrets) {
      const ran = boxed(`cat ${secret}`);
      expect(ran.status, secret).not.toBe(0);
      expect(ran.stdout, secret).not.toContain("SECRET");
    }
    expect(boxed(`test -e ${join(accountHome, ".ssh")}`).status).not.toBe(0);

    const ran = boxed("tool && echo cached > ~/.cache/cached.txt");

    expect(ran.stderr).toBe("");
    expect(ran.stdout).toBe("TOOL\n");
    expect(readFileSync(join(home, ".cache", "cached.txt"), "utf8")).toBe("cached\n");
    expect(boxed(`echo x > ${join(accountHome, ".cache", "x.txt")}`).status).not.toBe(0);
  });
});

describe.runIf(usable)("a coding job's Stop on this Linux computer", { timeout: 30_000 }, () => {
  afterEach(stopRunners);

  /** The app's Linux box, with the test's own folder bound in writable: its pretend programs and
   * the notes they leave are there, which the Mac's box writes as a temporary folder. */
  const linuxBoxed = ({
    home,
    scratch,
  }: {
    home: string;
    scratch: string;
  }): CodingJobPorts["box"] => {
    const box = linuxJobBox(
      {
        home,
        accountHome: home,
        atlasFolders: [join(home, ".atlas")],
        programs: [],
        filter: join(home, "coding-job-filter"),
        arch: process.arch,
      },
      () => ({ bwrap: BWRAP }),
    );
    return {
      ...box,
      around: (job) => {
        const boxed = box.around(job);
        return "refused" in boxed
          ? boxed
          : { ...boxed, args: [...boxed.args.slice(0, -1), "--bind", scratch, scratch, "--"] };
      },
    };
  };

  /** The process on this computer whose id in the job's box is `boxed`, of the job whose notes
   * are in `scratch`. */
  const outsideId = (scratch: string, boxed: number): number | null => {
    for (const name of readdirSync("/proc").filter((each) => /^\d+$/.test(each))) {
      try {
        const environment = readFileSync(`/proc/${name}/environ`, "utf8");
        const ids = /^NSpid:\s+(.*)$/m.exec(readFileSync(`/proc/${name}/status`, "utf8"))?.[1];
        const inBox = ids?.trim().split(/\s+/).map(Number);
        if (
          environment.includes(`FAKE_AGENT_CHILD=${join(scratch, "child.pid")}`) &&
          inBox &&
          inBox.length > 1 &&
          inBox.at(-1) === boxed
        ) {
          return Number(name);
        }
      } catch {
        // Gone, or not the user's.
      }
    }
    return null;
  };

  it("ends with the job a process it started that left its group and its parent, with no strays looked for", async () => {
    const { scratch, runner, ended } = testComputer("detach", { box: linuxBoxed });
    await runner.handlers["coding.start"](START);
    const notes = join(scratch, "child.pid");
    await until(() => existsSync(notes) && readFileSync(notes, "utf8").trim() !== "");
    const detached = outsideId(scratch, Number(readFileSync(notes, "utf8")));
    expect(detached).not.toBeNull();
    expect(await stillRunning(detached ?? 0, 100)).toBe(true);

    const stopped = await runner.handlers["coding.stop"]({ job_id: JOB });

    expect(stopped.state).toBe("stopped");
    expect(await stillRunning(detached ?? 0)).toBe(false);
    expect(ended.map((each) => each.state)).toEqual(["stopped"]);
  });
});
