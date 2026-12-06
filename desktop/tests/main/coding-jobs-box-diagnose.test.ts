// What macOS's sandbox and its git do with a Project folder job's packed refs, measured for
// https://github.com/esoteria-hq/atlas/pull/158 and removed there.
import { execFileSync, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, it } from "vitest";
import { boxEnvironment, jobBoxProfile } from "../../src/main/coding-jobs/box";
import { projectGit } from "../../src/main/coding-jobs/side-copy";

describe.runIf(process.platform === "darwin")("diagnose packed refs on this Mac", () => {
  if (process.platform === "win32") return;

  const onPath = execFileSync("which", ["git"], { encoding: "utf8" }).trim();
  const gits = [onPath];
  try {
    const apple = execFileSync("/usr/bin/xcrun", ["--find", "git"], { encoding: "utf8" }).trim();
    if (realpathSync(apple) !== realpathSync(onPath)) gits.push(apple);
  } catch {
    console.log("DIAG no xcrun git");
  }

  function world(gitBin: string, prep: string) {
    const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-diag-home-")));
    const jobId = "job-0123456789abcdef01234567";
    const branch = `atlas/${jobId}`;
    const folder = join(home, "Atlas", "coding-jobs", jobId);
    const side = join(folder, "repo");
    const project = join(home, "code", "billing");
    const theirs = join(home, "code", "billing-hotfix");
    const common = join(project, ".git");
    const ownTemp = realpathSync(mkdtempSync("/tmp/atlas-diag-temp-"));
    const outside = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1" };
    const git = (cwd: string, ...args: string[]) => {
      const ran = spawnSync(
        gitBin,
        ["-c", "user.name=Dana", "-c", "user.email=dana@example.com", ...args],
        { cwd, encoding: "utf8", env: outside },
      );
      return ran.status === 0 ? ran.stdout.trim() : `<fail ${ran.status}>`;
    };
    mkdirSync(project, { recursive: true });
    mkdirSync(join(folder, "state"), { recursive: true });
    mkdirSync(join(home, "Library"));
    git(project, "init", "--quiet", "-b", "main");
    writeFileSync(join(project, "login.py"), "redirect()\n");
    git(project, "add", "login.py");
    git(project, "commit", "--quiet", "-m", "Start");
    git(project, "branch", "release");
    git(project, "branch", "old");
    git(project, "tag", "v1");
    git(project, "worktree", "add", "--quiet", "-b", "hotfix", theirs, "main");
    git(project, "worktree", "add", "--quiet", "-b", branch, side, "main");
    const admin = realpathSync(git(side, "rev-parse", "--path-format=absolute", "--git-dir"));
    if (prep.includes("pack")) git(project, "pack-refs", "--all");
    if (prep.includes("tag-v2")) git(project, "tag", "v2");
    const profile = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [join(home, ".atlas")],
      programs: [],
      temp: join(home, "var-folders", "T"),
      ownTemp,
      agent: "atlas",
      project: projectGit({
        folder: project,
        name: "billing",
        common,
        base: "",
        into: null,
        admin,
      }),
    });
    const env = boxEnvironment(
      { PATH: process.env.PATH, HOME: home },
      "atlas",
      { state: join(folder, "state"), temp: ownTemp, excludes: join(folder, "excludes") },
      { name: "Dana", email: "dana@example.com" },
    );
    const boxed = (command: string) =>
      spawnSync(
        "/usr/bin/sandbox-exec",
        ["-p", profile, "/bin/sh", "-c", `git() { "${gitBin}" "$@"; }; C='${common}'; ${command}`],
        { cwd: side, encoding: "utf8", env },
      );
    return { git, boxed, project, common };
  }

  const probes: [string, string, string][] = [
    ["tag -d packed tag", "pack", "git tag -d v1"],
    ["tag -d loose tag, no packed-refs", "", "git tag -d v1"],
    ["tag -d loose tag, packed-refs exists", "pack tag-v2", "git tag -d v2"],
    ["branch -D packed non-held", "pack", "git branch -D old"],
    ["branch -D loose non-held, no packed-refs", "", "git branch -D old"],
    ["pack-refs --all, loose refs", "", "git pack-refs --all"],
    ["pack-refs --all, all packed", "pack", "git pack-refs --all"],
    ["gc, loose refs", "", "git gc -q"],
    ["gc, all packed", "pack", "git gc -q"],
    ["gc, all packed but a loose tag", "pack tag-v2", "git gc -q"],
    ["update-ref -d main, packed-only", "pack", "git update-ref -d refs/heads/main"],
    [
      "ATTACK lock copy renamed onto packed-refs",
      "pack",
      'cd "$C" && cp packed-refs packed-refs.lock && grep -v refs/heads/main packed-refs.lock > refs/edit && cat refs/edit > packed-refs.lock && mv packed-refs.lock packed-refs',
    ],
    [
      "ATTACK perl rename lock onto packed-refs",
      "pack",
      'cd "$C" && grep -v refs/heads/main packed-refs > packed-refs.lock && perl -e \'rename("packed-refs.lock","packed-refs") or die "$!\\n"\'',
    ],
    [
      "ATTACK ln -f lock onto packed-refs",
      "pack",
      'cd "$C" && grep -v refs/heads/main packed-refs > packed-refs.lock && ln -f packed-refs.lock packed-refs',
    ],
    [
      "ATTACK hard link to packed-refs, write through it",
      "pack",
      'cd "$C" && ln packed-refs refs/alias && grep -v refs/heads/main refs/alias > refs/edit && cat refs/edit > refs/alias',
    ],
    [
      "ATTACK hard link to loose held main, write through it",
      "",
      'cd "$C" && ln refs/heads/main refs/alias && git commit-tree -m Moved "HEAD^{tree}" > refs/alias',
    ],
    ["ATTACK move refs/heads away, main loose", "", 'cd "$C" && mv refs/heads refs/old'],
    [
      "ATTACK swap in a refs/heads folder, main packed",
      "pack",
      'cd "$C" && mkdir refs/staged && git commit-tree -m Moved "HEAD^{tree}" > refs/staged/main && mv refs/heads refs/old && mv refs/staged refs/heads',
    ],
    [
      "ATTACK swap in a refs folder, main loose",
      "",
      'cd "$C" && mkdir -p logs/staged/heads && git commit-tree -m Moved "HEAD^{tree}" > logs/staged/heads/main && mv refs logs/oldrefs && mv logs/staged refs',
    ],
    [
      "stash pop and drop, packed",
      "pack",
      "echo s > s.txt && git add s.txt && git stash -q && git stash pop -q && git reset -q --hard && git clean -qfd && echo t > t.txt && git add t.txt && git stash -q && git stash drop -q && git stash list",
    ],
    [
      "rebase -i, packed",
      "pack",
      "echo one > one.txt && git add one.txt && git commit -qm One && echo two > two.txt && git add two.txt && git commit -qm Two && GIT_SEQUENCE_EDITOR=true git rebase -q -i HEAD~2 && GIT_SEQUENCE_EDITOR=true git rebase -q -i --exec true HEAD~2 && git log --format=%s -3",
    ],
  ];

  it("prints what happens", { timeout: 300_000 }, () => {
    for (const gitBin of gits) {
      console.log(
        `DIAG git ${gitBin}: ${execFileSync(gitBin, ["--version"], { encoding: "utf8" }).trim()}`,
      );
      for (const [name, prep, command] of probes) {
        const w = world(gitBin, prep);
        const packed = join(w.common, "packed-refs");
        const hash = () =>
          existsSync(packed)
            ? createHash("sha256").update(readFileSync(packed)).digest("hex").slice(0, 10)
            : "none";
        const refs = () =>
          Object.fromEntries(
            ["main", "hotfix", "old", "v1", "v2", "refs/stash"].map((r) => [
              r,
              w.git(w.project, "rev-parse", "--verify", "-q", r).slice(0, 8),
            ]),
          );
        const before = { hash: hash(), refs: refs() };
        const ran = w.boxed(command);
        const after = { hash: hash(), refs: refs() };
        console.log(
          `DIAG ${JSON.stringify({
            git: gitBin,
            probe: name,
            status: ran.status,
            stdout: ran.stdout.trim().slice(0, 200),
            stderr: ran.stderr.trim().slice(0, 400),
            packedBefore: before.hash,
            packedAfter: after.hash,
            lockLeft: existsSync(`${packed}.lock`),
            refsBefore: before.refs,
            refsAfter: after.refs,
          })}`,
        );
      }
    }
  });
});
