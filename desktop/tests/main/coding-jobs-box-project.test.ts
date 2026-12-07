// A Project folder job's box on real macOS: git works in its side copy, but it rewrites no
// packed-refs and moves no branch checked out elsewhere, by git, by hand or by moving a folder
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
    const team = join(home, "code", "billing-team");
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
    git(project, "worktree", "add", "--quiet", "-b", "team/fix", team, "main");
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
    const packed = join(common, "packed-refs");
    const held = ["main", "hotfix", "team/fix"];
    const heldAt = () => held.map((name) => git(project, "rev-parse", name));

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

    it("stashes, tags, and makes and moves branches, the user's among them, but deletes a branch or tag only while git hasn't packed it", () => {
      git(project, "pack-refs", "--all");
      const ran = boxed(
        "echo stashed > stashed.txt && git add stashed.txt && git stash -q && git stash list | grep -q . &&" +
          " git stash pop -q && git reset -q --hard && git clean -qfd &&" +
          " git tag job-v2 && git tag -a job-v3 -m Annotated &&" +
          " git branch extra && git branch -f release HEAD",
      );

      expect(ran.status, ran.stderr).toBe(0);
      for (const deleting of ["git tag -d v1", "git branch -D old"]) {
        expect(boxed(deleting).status, deleting).not.toBe(0);
      }
      const loose = boxed("git tag -d job-v3 && git branch -D extra");

      expect(loose.status, loose.stderr).toBe(0);
      expect(refs()).toEqual(
        expect.arrayContaining(["refs/tags/job-v2", "refs/tags/v1", "refs/heads/old"]),
      );
      expect(refs()).not.toContain("refs/tags/job-v3");
      expect(refs()).not.toContain("refs/heads/extra");
      expect(git(project, "rev-parse", "release")).toBe(git(project, "rev-parse", branch));
      expect(git(project, "stash", "list")).toBe("");
    });

    it("moves or drops neither the user's checked-out branch nor another worktree's, packed, by git or by editing or replacing packed-refs, and reads them", () => {
      git(project, "pack-refs", "--all");
      const before = heldAt();
      const content = readFileSync(packed, "utf8");

      for (const name of held) {
        const moved = `git update-ref refs/heads/${name} "$(git commit-tree -m Moved HEAD^{tree})"`;
        expect(boxed(moved).status, name).not.toBe(0);
        expect(boxed(`git update-ref -d refs/heads/${name}`).status, name).not.toBe(0);
      }
      const lock = `${packed}.lock`;
      const edits = [
        `grep -v refs/heads/main '${packed}' > edited && mv edited '${packed}'`,
        `echo "$(git rev-parse HEAD) refs/heads/main" >> '${packed}'`,
        `grep -v refs/heads/main '${packed}' > '${lock}' && mv '${lock}' '${packed}'`,
        `grep -v refs/heads/main '${packed}' > '${lock}' && ln -f '${lock}' '${packed}'`,
        `ln '${packed}' '${join(common, "refs", "linked")}'`,
      ].map((edit) => [edit, boxed(edit).status] as const);
      rmSync(lock, { force: true });

      for (const [edit, status] of edits) expect(status, edit).not.toBe(0);
      expect(readFileSync(packed, "utf8")).toBe(content);
      expect(
        boxed(`git rev-parse ${held.join(" ")}`)
          .stdout.trim()
          .split("\n"),
      ).toEqual(before);
      expect(heldAt()).toEqual(before);
    });

    it("moves or drops no checked-out branch by moving a folder above it aside or one into its place", () => {
      git(project, "pack-refs", "--all");
      const before = heldAt();
      const heads = join(common, "refs", "heads");
      writeFileSync(join(heads, "main"), `${before[0]}\n`);
      const staged = join(common, "refs", "staged");
      const swapped = (folder: string, ref: string) =>
        `mkdir -p '${join(staged, ref, "..")}' && git commit-tree -m Moved 'HEAD^{tree}' > '${join(staged, ref)}' &&` +
        ` mv '${folder}' '${folder}.moved' && mv '${staged}' '${folder}'`;
      const tries = [
        `mv '${heads}' '${join(common, "refs", "moved")}'`,
        `mv '${join(common, "refs")}' '${join(common, "logs", "moved")}'`,
        `mv '${join(heads, "team")}' '${join(heads, "moved")}'`,
        swapped(heads, "main"),
        swapped(join(heads, "team"), "fix"),
        swapped(join(common, "refs"), "heads/main"),
      ].map((command) => [command, boxed(command).status] as const);
      rmSync(staged, { recursive: true, force: true });

      for (const [command, status] of tries) expect(status, command).not.toBe(0);
      expect(heldAt()).toEqual(before);
      expect(readFileSync(join(heads, "main"), "utf8").trim()).toBe(before[0]);
    });

    it("rebases and rewrites its history, but neither git pack-refs nor gc packs a ref", () => {
      git(project, "pack-refs", "--all");
      const tree = git(project, "rev-parse", "main^{tree}");
      const usersOwn = git(project, "commit-tree", tree, "-p", "main", "-m", "The user's own");
      git(project, "branch", "-f", "release", usersOwn);

      const ran = boxed(
        "echo one > one.txt && git add one.txt && git commit -qm One &&" +
          " echo two > two.txt && git add two.txt && git commit -qm Two &&" +
          " git rebase -q release && GIT_SEQUENCE_EDITOR=true git rebase -q -i HEAD~2 &&" +
          " git commit -q --amend -m 'Rewritten' && git commit-graph write --reachable && git tag job-loose",
      );
      const content = readFileSync(packed, "utf8");

      expect(ran.status, ran.stderr).toBe(0);
      expect(boxed("git pack-refs --all").status).not.toBe(0);
      boxed("git gc -q");
      expect(readFileSync(packed, "utf8")).toBe(content);
      expect(existsSync(join(common, "refs", "tags", "job-loose"))).toBe(true);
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

    it("makes no lock of the user's staged work or settings, but takes a ref's, which gc's reflog expiry takes of every worktree's HEAD", () => {
      const blocking = [
        join(common, "index.lock"),
        join(common, "config.lock"),
        join(common, "shallow.lock"),
        join(common, "shallow"),
        join(theirAdmin, "index.lock"),
      ];
      const tries = blocking.map((path) => [path, boxed(`: > '${path}'`).status] as const);
      const taken = [
        join(common, "packed-refs.lock"),
        join(common, "HEAD.lock"),
        join(theirAdmin, "HEAD.lock"),
        join(admin, "index.lock"),
      ].map((path) => [path, boxed(`: > '${path}' && rm '${path}'`).status] as const);

      for (const [path, status] of tries) expect(status, path).not.toBe(0);
      for (const path of blocking) expect(existsSync(path), path).toBe(false);
      for (const [path, status] of taken) expect(status, path).toBe(0);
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
