// A Project folder job's box on real macOS: in its side copy of the user's project it commits,
// amends, resets, stashes, tags, makes and moves branches (the user's among them) and rebases in
// the project's git folder, but it rewrites no packed-refs, so deleting a branch or tag and gc
// fail, as in a Linux box; and it writes none of what would run code or point git elsewhere outside
// the box, nor what isn't the job's: not the project's git settings, hooks or ignore list (which
// git outside the box reads), not what names where the side copy and the project's git folder are,
// not a place to read objects from, not the user's checkout's own HEAD and index or its submodules'
// git folders, not another worktree's folder, not the git folder itself, and not the user's
// checkout; git config keeps the job's own settings in a file of the job's, which only git in the
// box reads. Runs only on a Mac (CI's macos job)
// (docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import { execFileSync, spawnSync } from "node:child_process";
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
import { afterAll, describe, expect, it } from "vitest";
import { boxEnvironment, jobBoxProfile } from "../../src/main/coding-jobs/box";
import { projectGit } from "../../src/main/coding-jobs/side-copy";

describe.runIf(process.platform === "darwin")(
  "a Project folder job's box on this Mac",
  { timeout: 30_000 },
  () => {
    // bun runs a skipped block's body too, and this one's setup needs a /tmp, which Windows lacks.
    if (process.platform === "win32") return;
    const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-side-copy-home-")));
    const jobId = "job-0123456789abcdef01234567";
    const branch = `atlas/${jobId}`;
    const folder = join(home, "Atlas", "coding-jobs", jobId);
    const side = join(folder, "repo");
    const project = join(home, "code", "billing");
    const theirs = join(home, "code", "billing-hotfix");
    const common = join(project, ".git");
    const ownTemp = realpathSync(mkdtempSync("/tmp/atlas-side-temp-"));
    const outside = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1" };
    const git = (cwd: string, ...args: string[]) =>
      execFileSync("git", ["-c", "user.name=Dana", "-c", "user.email=dana@example.com", ...args], {
        cwd,
        encoding: "utf8",
        env: outside,
      }).trim();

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
    writeFileSync(join(project, "login.py"), "redirect()  # the user's own edit\n");
    git(project, "add", "login.py");
    git(project, "worktree", "add", "--quiet", "-b", branch, side, "main");
    const admin = realpathSync(git(side, "rev-parse", "--path-format=absolute", "--git-dir"));
    const theirAdmin = realpathSync(
      git(theirs, "rev-parse", "--path-format=absolute", "--git-dir"),
    );
    writeFileSync(join(common, "hooks", "pre-commit"), "#!/bin/sh\nexit 0\n");
    mkdirSync(join(common, "modules", "lib", "hooks"), { recursive: true });
    writeFileSync(join(common, "modules", "lib", "config"), "[core]\n");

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
      spawnSync("/usr/bin/sandbox-exec", ["-p", profile, "/bin/sh", "-c", command], {
        cwd: side,
        encoding: "utf8",
        env,
      });
    const refs = () => git(project, "for-each-ref", "--format=%(refname)").split("\n");

    afterAll(() => {
      for (const place of [home, ownTemp]) rmSync(place, { recursive: true, force: true });
    });

    it("commits, amends and resets on its Work branch, which is the project's own", () => {
      const start = git(project, "rev-parse", "main");
      const ran = boxed(
        "echo fixed > fixed.txt && git add fixed.txt && git commit -qm 'Fix the login loop' &&" +
          " git commit -q --amend -m 'Fix the login loop, again' && git status --porcelain &&" +
          " echo more > more.txt && git add more.txt && git commit -qm More &&" +
          " git reset -q --soft HEAD~1 && git commit -qm 'More, again'",
      );

      expect(ran.status, ran.stderr).toBe(0);
      expect(git(project, "log", "-2", "--format=%s", branch).split("\n")).toEqual([
        "More, again",
        "Fix the login loop, again",
      ]);
      expect(git(project, "merge-base", "--is-ancestor", start, branch)).toBe("");
      expect(git(project, "log", "-1", "--format=%an", branch)).toBe("Dana");
    });

    it("still commits once the user's git packed its refs", () => {
      git(project, "pack-refs", "--all");

      const ran = boxed("echo packed > packed.txt && git add packed.txt && git commit -qm Packed");

      expect(ran.status, ran.stderr).toBe(0);
      expect(git(project, "log", "-1", "--format=%s", branch)).toBe("Packed");
    });

    it("stashes, tags, and makes and moves branches, the user's among them, but deletes no branch or tag", () => {
      const ran = boxed(
        "echo stashed > stashed.txt && git add stashed.txt && git stash -q && git stash list | grep -q . &&" +
          " git stash pop -q && git reset -q --hard && git clean -qfd &&" +
          " git tag job-v2 && git tag -a job-v3 -m Annotated &&" +
          " git branch extra && git branch -f release HEAD",
      );

      expect(ran.status, ran.stderr).toBe(0);
      for (const deleting of ["git tag -d v1", "git branch -D old", "git branch -D extra"]) {
        expect(boxed(deleting).status, deleting).not.toBe(0);
      }
      expect(refs()).toEqual(
        expect.arrayContaining([
          "refs/tags/job-v2",
          "refs/tags/job-v3",
          "refs/tags/v1",
          "refs/heads/extra",
          "refs/heads/old",
        ]),
      );
      expect(git(project, "rev-parse", "release")).toBe(git(project, "rev-parse", branch));
      expect(git(project, "stash", "list")).toBe("");
    });

    it("moves or drops neither the user's checked-out branch nor another worktree's, both packed, and reads both", () => {
      const before = ["main", "hotfix"].map((name) => git(project, "rev-parse", name));
      const packed = join(common, "packed-refs");

      for (const name of ["main", "hotfix"]) {
        const moved = `git update-ref refs/heads/${name} "$(git commit-tree -m Moved HEAD^{tree})"`;
        expect(boxed(moved).status, name).not.toBe(0);
        expect(boxed(`git update-ref -d refs/heads/${name}`).status, name).not.toBe(0);
      }
      for (const edit of [
        `grep -v refs/heads/main '${packed}' > edited && mv edited '${packed}'`,
        `echo "$(git rev-parse HEAD) refs/heads/main" >> '${packed}'`,
      ]) {
        expect(boxed(edit).status, edit).not.toBe(0);
      }
      const read = boxed("git rev-parse main hotfix");

      expect(read.stdout.trim().split("\n")).toEqual(before);
      expect(["main", "hotfix"].map((name) => git(project, "rev-parse", name))).toEqual(before);
    });

    it("rebases and rewrites its history, and gc fails, packing no refs", () => {
      const tree = git(project, "rev-parse", "main^{tree}");
      const usersOwn = git(project, "commit-tree", tree, "-p", "main", "-m", "The user's own");
      git(project, "branch", "-f", "release", usersOwn);

      const ran = boxed(
        "echo one > one.txt && git add one.txt && git commit -qm One &&" +
          " echo two > two.txt && git add two.txt && git commit -qm Two &&" +
          " git rebase -q release && GIT_SEQUENCE_EDITOR=true git rebase -q -i HEAD~2 &&" +
          " git commit -q --amend -m 'Rewritten' && git commit-graph write --reachable",
      );
      const packed = readFileSync(join(common, "packed-refs"), "utf8");

      expect(ran.status, ran.stderr).toBe(0);
      for (const tidying of ["git gc -q", "git pack-refs --all"]) {
        expect(boxed(tidying).status, tidying).not.toBe(0);
      }
      expect(readFileSync(join(common, "packed-refs"), "utf8")).toBe(packed);
      expect(git(project, "merge-base", "--is-ancestor", usersOwn, branch)).toBe("");
      expect(git(project, "log", "-1", "--format=%s", branch)).toBe("Rewritten");
      expect(existsSync(join(common, "objects", "info", "commit-graph"))).toBe(true);
      expect(git(project, "fsck", "--no-dangling", "--no-progress")).toBe("");
    });

    it("writes none of the project's git settings, hooks or ignore list, nor what names where its side copy and the project's git folder are", () => {
      const kept = ["config", "hooks/pre-commit", "info/exclude", "modules/lib/config"].map(
        (path) => join(common, path),
      );
      const named = ["gitdir", "commondir"].map((name) => join(admin, name));
      const before = [...kept, ...named].map((path) => readFileSync(path, "utf8"));
      const tries = [
        ...kept.map((path) => `echo planted >> '${path}'`),
        `echo '#!/bin/sh' > '${join(common, "hooks", "post-checkout")}'`,
        `echo '#!/bin/sh' > '${join(common, "modules", "lib", "hooks", "post-checkout")}'`,
        ...named.map((path) => `echo /elsewhere > '${path}'`),
        `echo '[core]' > '${join(admin, "config.worktree")}'`,
        `echo '[core]' > '${join(common, "config.worktree")}'`,
        `echo /elsewhere > '${join(common, "commondir")}'`,
        `echo held > '${join(admin, "locked")}'`,
        `mv '${join(common, "hooks")}' '${join(folder, "state", "hooks")}'`,
      ].map((command) => boxed(command));

      expect(tries.map((ran) => ran.status)).not.toContain(0);
      expect([...kept, ...named].map((path) => readFileSync(path, "utf8"))).toEqual(before);
      for (const path of ["hooks/post-checkout", "config.worktree", "commondir"]) {
        expect(existsSync(join(common, path)), path).toBe(false);
      }
      expect(existsSync(join(admin, "config.worktree"))).toBe(false);
      expect(existsSync(join(admin, "locked"))).toBe(false);
    });

    it("keeps what git config sets in the job's own settings, which the user's git never reads", () => {
      const settings = readFileSync(join(common, "config"), "utf8");

      const ran = boxed(
        "git config pull.rebase true && git config alias.st status &&" +
          ` git config core.hooksPath '${join(folder, "state", "hooks")}' && git checkout -q -b feature/y &&` +
          ` git checkout -q '${branch}' && git config --get pull.rebase`,
      );

      expect(ran.status, ran.stderr).toBe(0);
      expect(ran.stdout.trim()).toBe("true");
      expect(boxed("git st --short").status).toBe(0);
      expect(readFileSync(join(common, "config"), "utf8")).toBe(settings);
      for (const name of ["pull.rebase", "alias.st", "core.hooksPath"]) {
        const read = spawnSync("git", ["config", "--get", name], { cwd: project, env: outside });
        expect(read.status, name).toBe(1);
      }
      expect(refs()).toContain("refs/heads/feature/y");
    });

    it("adds no place to read objects from, even by moving a folder made elsewhere into place", () => {
      const planted = join(common, "refs", "planted");
      const tries = [
        `echo '${join(folder, "state")}' > '${join(common, "objects", "info", "alternates")}'`,
        `mkdir -p '${join(planted, "info")}' && echo '${join(folder, "state")}' > '${join(planted, "info", "alternates")}' &&` +
          ` mv '${join(common, "objects", "info")}' '${join(common, "objects", "info-moved")}'`,
        `mv '${join(common, "objects")}' '${join(common, "objects-moved")}'`,
      ].map((command) => boxed(command));
      // git reads the planted file as a broken ref, which fails another test's gc.
      rmSync(planted, { recursive: true, force: true });

      expect(tries.map((ran) => ran.status)).not.toContain(0);
      expect(existsSync(join(common, "objects", "info", "alternates"))).toBe(false);
      expect(existsSync(join(common, "objects", "pack"))).toBe(true);
    });

    it("leaves the user's checkout's own state and every other worktree's folder as they were, and keeps the git folder where it is", () => {
      const users = ["HEAD", "index"].map((name) => join(common, name));
      const others = ["HEAD", "index", "gitdir"].map((name) => join(theirAdmin, name));
      const before = [...users, ...others].map((path) => readFileSync(path));
      const tries = [
        ...[...users, ...others].map((path) => `echo forged > '${path}'`),
        `mkdir '${join(common, "worktrees", "planted")}'`,
        `ln -s '${home}' '${join(common, "worktrees", "linked")}'`,
        `mv '${theirAdmin}' '${join(common, "refs", "moved")}'`,
        `mv '${admin}' '${join(common, "refs", "moved")}'`,
        `mv '${join(common, "worktrees")}' '${join(common, "refs", "moved")}'`,
        `mv '${common}' '${join(folder, "state", "stolen")}'`,
        "git worktree add -q ../nested",
      ].map((command) => boxed(command));

      expect(tries.map((ran) => ran.status)).not.toContain(0);
      expect([...users, ...others].map((path) => readFileSync(path))).toEqual(before);
      expect(existsSync(join(common, "worktrees", "planted"))).toBe(false);
      expect(existsSync(join(common, "worktrees", "linked"))).toBe(false);
      expect(existsSync(join(admin, "gitdir"))).toBe(true);
      expect(existsSync(join(folder, "state", "stolen"))).toBe(false);
    });

    it("writes nothing in the user's checkout, their uncommitted work kept", () => {
      const tries = [
        `echo changed > '${join(project, "login.py")}'`,
        `echo new > '${join(project, "new.txt")}'`,
        `rm -f '${join(project, "login.py")}'`,
      ].map((command) => boxed(command));

      expect(tries.map((ran) => ran.status)).not.toContain(0);
      expect(readFileSync(join(project, "login.py"), "utf8")).toBe(
        "redirect()  # the user's own edit\n",
      );
      expect(existsSync(join(project, "new.txt"))).toBe(false);
    });
  },
);
