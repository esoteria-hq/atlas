// What a coding job on this Mac is handed besides its prompt
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  symlinkSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { giveSkills } from "../../src/main/coding-jobs/skills";
import { NotHanded } from "../../src/main/coding-jobs/uploads";
import {
  BRANCH,
  files,
  git,
  JOB,
  testComputer,
  outside,
  PNG,
  SKILL_NAMES,
  SKILLS,
  STANDS_IN_FOR_A_MAC,
  START,
  stopRunners,
  until,
} from "./coding-jobs-mac";

afterEach(stopRunners);

const base64 = (text: string | Buffer) => Buffer.from(text).toString("base64");

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "the files a coding job on this Mac is handed",
  { timeout: 30_000 },
  () => {
    it("puts them in its repository's uploads/, names them in the turn's prompt, and keeps them out of commits", async () => {
      const { home, runner, ended } = testComputer();
      const before = files(home);

      await runner.handlers["coding.start"]({
        ...START,
        attachments: [
          { name: "broken-login.png", data: PNG.toString("base64"), image: true },
          { name: "../../../escape.log", data: base64("TypeError\n"), image: false },
        ],
      });
      await until(() => ended.length === 1);
      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Here it is again",
        attachments: [{ name: "escape.log", data: base64("Again\n"), image: false }],
        mode: "queue",
      });
      await until(() => ended.length === 2);

      const folder = join(home, "Atlas", "coding-jobs", JOB);
      const repository = join(folder, "repo");
      expect(readFileSync(join(repository, "uploads", "broken-login.png"))).toEqual(PNG);
      // A name is only ever a plain file name in uploads/, and never over a file there.
      expect(readFileSync(join(repository, "uploads", "escape.log"), "utf8")).toBe("TypeError\n");
      expect(readFileSync(join(repository, "uploads", "escape-2.log"), "utf8")).toBe("Again\n");
      const first = readFileSync(join(folder, "turn-1.txt"), "utf8");
      expect(first).toContain(START.prompt);
      expect(first).toContain("- uploads/broken-login.png (an image");
      expect(first).toContain("- uploads/escape.log");
      expect(readFileSync(join(folder, "turn-2.txt"), "utf8")).toContain("- uploads/escape-2.log");
      // The coding agent committed everything git doesn't leave out: none of them.
      const committed = git(repository, "ls-tree", "-r", "--name-only", BRANCH);
      expect(committed).not.toContain("uploads/");
      expect(ended.map((each) => each.state)).toEqual(["done", "done"]);
      const mine = `Atlas/coding-jobs/${JOB}/`;
      expect(files(home).filter((path) => !path.startsWith(mine))).toEqual(before);
    });

    it("writes none of them through a link the repository or its coding agent put at uploads/", async () => {
      const { runner, ended } = testComputer("plant");
      const outsideBefore = files(outside);
      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Here is the log",
        attachments: [{ name: "escape.log", data: base64("TypeError\n"), image: false }],
        mode: "queue",
      });
      await until(() => ended.length === 2);

      expect(ended[1]).toMatchObject({ state: "failed" });
      expect(ended[1]?.error).toContain("uploads");
      expect(files(outside)).toEqual(outsideBefore);
    });
  },
);

describe("Atlas's coding skills on this Mac", { timeout: 30_000 }, () => {
  const carried = Object.fromEntries(
    files(SKILLS).map((path) => [path, readFileSync(join(SKILLS, path), "utf8")]),
  );

  function given(folder: string): Record<string, string> {
    return Object.fromEntries(
      files(folder).map((path) => [path, readFileSync(join(folder, path), "utf8")]),
    );
  }

  it("are carried from the repository's coding agent folder, all seven", () => {
    expect(readdirSync(SKILLS).sort()).toEqual(SKILL_NAMES);
    for (const name of SKILL_NAMES)
      expect(carried[join(name, "SKILL.md")]).toContain(`name: ${name}`);
  });

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "reach the user's Claude Code as a plugin in the job's folder, and nothing goes in their own settings",
    async () => {
      const { home, scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const plugin = join(home, "Atlas", "coding-jobs", JOB, "coding-skills");
      const agent = readFileSync(join(scratch, "agent.log"), "utf8");
      expect(agent).toContain(`--plugin-dir ${plugin}`);
      expect(given(join(plugin, "skills"))).toEqual(carried);
      expect(
        JSON.parse(readFileSync(join(plugin, ".claude-plugin", "plugin.json"), "utf8")),
      ).toMatchObject({
        name: "atlas",
      });
      for (const own of [".claude", ".codex", ".config", ".agents"]) {
        expect(existsSync(join(home, own))).toBe(false);
      }
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "reach Atlas's coding agent through its configuration's skills path in the job's folder",
    async () => {
      const { home, scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"]({
        ...START,
        agent: "atlas",
        relay: {
          base_url: "https://atlas.example.com/model-relay/dana/v1",
          token: "t",
          wire: "responses",
        },
      });
      await until(() => ended.length === 1);

      const config = JSON.parse(readFileSync(join(scratch, "opencode.json"), "utf8")) as {
        skills: string[];
        permissions: unknown[];
      };
      const skills = join(home, "Atlas", "coding-jobs", JOB, "coding-skills", "skills");
      expect(config.skills).toEqual([skills]);
      expect(config.permissions[0]).toEqual({ action: "*", resource: "*", effect: "allow" });
      expect(given(skills)).toEqual(carried);
      expect(ended[0]?.state).toBe("done");
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "reach the user's Codex as its repository's skills, which git leaves out",
    async () => {
      const { home, scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"]({ ...START, agent: "codex" });
      await until(() => ended.length === 1);

      const repository = join(home, "Atlas", "coding-jobs", JOB, "repo");
      expect(readFileSync(join(scratch, "skills.seen"), "utf8").trim().split("\n")).toEqual(
        SKILL_NAMES,
      );
      expect(given(join(repository, ".agents", "skills"))).toEqual(carried);
      expect(ended[0]).toMatchObject({ state: "done", summary: "Fixed the redirect loop." });
      expect(git(repository, "ls-tree", "-r", "--name-only", BRANCH)).not.toContain(".agents/");
      for (const own of [".claude", ".codex", ".config", ".agents"]) {
        expect(existsSync(join(home, own))).toBe(false);
      }
    },
  );

  it.skipIf(process.platform === "win32")(
    "refuses a dangling symlink planted at .agents/skills/<name> without creating the outside target",
    () => {
      const root = mkdtempSync(join(tmpdir(), "atlas-skills-symlink-"));
      try {
        const jobFolder = join(root, "job");
        const repoSkills = join(jobFolder, "repo", ".agents", "skills");
        const outsideTarget = join(root, "outside-target");
        const skillName = SKILL_NAMES[0] ?? "";
        mkdirSync(repoSkills, { recursive: true });
        symlinkSync(outsideTarget, join(repoSkills, skillName));

        expect(() => giveSkills(SKILLS, jobFolder, "codex")).toThrow(NotHanded);
        expect(existsSync(outsideTarget)).toBe(false);
      } finally {
        rmSync(root, { recursive: true, force: true });
      }
    },
  );
});
