// A Project folder job's box on real macOS: in its side copy of the user's project it commits,
// amends and resets on its Work branch, which writes the parts of the project's git folder a
// commit needs, but it writes nothing else of the project: not its git settings, hooks or ignore
// list (which git outside the box reads), not what names where the side copy and the project's git
// folder are, not the user's other branches, stashes or tags, not an object the project has, and
// not the user's checkout. Runs only on a Mac (CI's macos job)
// (docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import { execFileSync, spawnSync } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, describe, expect, it } from "vitest";
import { boxEnvironment, jobBoxProfile } from "../../src/main/coding-jobs/box";

describe.runIf(process.platform === "darwin")(
  "a Project folder job's box on this Mac",
  { timeout: 30_000 },
  () => {
    const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-side-copy-home-")));
    const jobId = "job-0123456789abcdef01234567";
    const branch = `atlas/${jobId}`;
    const folder = join(home, "Atlas", "coding-jobs", jobId);
    const side = join(folder, "repo");
    const project = join(home, "code", "billing");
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
    git(project, "tag", "v1");
    writeFileSync(join(project, "login.py"), "redirect()  # the user's own edit\n");
    git(project, "worktree", "add", "--quiet", "-b", branch, side, "main");
    const admin = realpathSync(git(side, "rev-parse", "--path-format=absolute", "--git-dir"));
    writeFileSync(join(common, "hooks", "pre-commit"), "#!/bin/sh\nexit 0\n");
    const start = git(project, "rev-parse", "main");

    const profile = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [join(home, ".atlas")],
      programs: [],
      temp: join(home, "var-folders", "T"),
      ownTemp,
      agent: "atlas",
      project: { checkout: project, common, admin, branch },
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
    /** An object the project has, by its path in the project's git folder. */
    const anObject = () => {
      const sha = git(project, "rev-parse", "main^{tree}");
      return join(common, "objects", sha.slice(0, 2), sha.slice(2));
    };

    afterAll(() => {
      for (const place of [home, ownTemp]) rmSync(place, { recursive: true, force: true });
    });

    it("commits, amends and resets on its Work branch, which is the project's own", () => {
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

    it("writes none of the project's git settings, hooks or ignore list, nor what names where its side copy and the project's git folder are", () => {
      const kept = ["config", "hooks/pre-commit", "info/exclude"].map((path) => join(common, path));
      const named = ["gitdir", "commondir"].map((name) => join(admin, name));
      const before = [...kept, ...named].map((path) => readFileSync(path, "utf8"));
      const tries = [
        ...kept.map((path) => `echo planted >> '${path}'`),
        `echo '#!/bin/sh' > '${join(common, "hooks", "post-checkout")}'`,
        ...named.map((path) => `echo /elsewhere > '${path}'`),
        `echo '[core]' > '${join(admin, "config.worktree")}'`,
        `echo held > '${join(admin, "locked")}'`,
        "git config core.hooksPath /tmp",
      ].map((command) => boxed(command));

      expect(tries.map((ran) => ran.status)).not.toContain(0);
      expect([...kept, ...named].map((path) => readFileSync(path, "utf8"))).toEqual(before);
      expect(existsSync(join(common, "hooks", "post-checkout"))).toBe(false);
      expect(existsSync(join(admin, "config.worktree"))).toBe(false);
      expect(existsSync(join(admin, "locked"))).toBe(false);
    });

    it("changes none of the user's other branches, stashes or tags", () => {
      const refs = () => git(project, "for-each-ref", "--format=%(refname) %(objectname)");
      const before = refs();
      const tries = [
        "git branch other",
        "git tag mine",
        "echo stashed > stashed.txt && git add stashed.txt && git stash",
        "git update-ref refs/heads/main HEAD",
        "git branch -f release HEAD",
        `echo forged > '${join(common, "packed-refs")}'`,
      ].map((command) => boxed(command));

      expect(tries.map((ran) => ran.status)).not.toContain(0);
      expect(refs()).toBe(before);
    });

    it("removes, changes or replaces no object the project has, nor adds a place to read objects from", () => {
      const object = anObject();
      const before = readFileSync(object);
      const mode = statSync(object).mode;
      const linked = join(common, "objects", "00", "tmp_obj_linked");
      const tries = [
        `rm -f '${object}'`,
        `chmod 644 '${object}'`,
        `echo forged > '${join(folder, "state", "forged")}' ; mv -f '${join(folder, "state", "forged")}' '${object}'`,
        `mkdir -p '${join(common, "objects", "00")}' && ln '${join(common, "config")}' '${linked}' && echo planted >> '${linked}'`,
        `echo '${join(folder, "state")}' > '${join(common, "objects", "info", "alternates")}'`,
      ].map((command) => boxed(command));

      expect(tries.map((ran) => ran.status)).not.toContain(0);
      expect(readFileSync(object)).toEqual(before);
      expect(statSync(object).mode).toBe(mode);
      expect(readFileSync(join(common, "config"), "utf8")).not.toContain("planted");
      expect(existsSync(join(common, "objects", "info", "alternates"))).toBe(false);
      expect(readdirSync(join(common, "objects", "info"))).not.toContain("alternates");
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
