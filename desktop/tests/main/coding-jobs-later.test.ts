// Coding jobs on this Mac, past their first turn: a follow-up on the same session and pull
// request, a session taken up again after its process died, and what a job is handed and writes
// as it goes (coding-jobs.test.ts has its start, its folder and its stop; split for time).
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { CodingJobOnTheMac } from "../../src/contract/generated";
import { DeviceRefused } from "../../src/main/device/asks";
import { localCodingJobs } from "../../src/main/coding-jobs/jobs";
import {
  COMPUTER,
  files,
  IN_PROJECT,
  JOB,
  testComputer,
  OPENCODE,
  PNG,
  runners,
  STANDS_IN_FOR_A_MAC,
  START,
  stopRunners,
  until,
} from "./coding-jobs-mac";

afterEach(stopRunners);

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "coding jobs on this Mac, past their first turn",
  { timeout: 30_000 },
  () => {
    it("takes a follow-up after its end on the same session, and pushes onto the same pull request", async () => {
      const { scratch, runner, ended } = testComputer();
      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const again = await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Fix mobile too",
      });
      await until(() => ended.length === 2);

      expect(again).toMatchObject({ state: "working", restarted: true });
      const [first, second] = readFileSync(join(scratch, "agent.log"), "utf8").trim().split("\n");
      const session = first?.match(/--session-id (\S+)/)?.[1];
      expect(second).toContain(`--resume ${session}`);
      expect(ended[1]).toMatchObject({
        state: "done",
        pr_url: "https://github.com/acme/site/pull/7",
      });
      expect(ended[1]?.commits).toHaveLength(2);
      const created = readFileSync(join(scratch, "gh.log"), "utf8").match(/pr create/g);
      expect(created).toHaveLength(1);
      // The first end is no longer told.
      runner.heard(JOB);
      runner.tellAgain();
      expect(ended).toHaveLength(2);
    });

    it("takes its session up again when its process dies with a follow-up kept, and tells it", async () => {
      const { home, scratch, runner, ended } = testComputer("dies");
      const folder = join(home, "Atlas", "coding-jobs", JOB);
      const events = join(folder, "events.jsonl");
      await runner.handlers["coding.start"](START);
      await until(() => existsSync(events) && readFileSync(events, "utf8").includes("isReplay"));
      await runner.handlers["coding.reply"]({ job_id: JOB, prompt: "Fix mobile too" });

      writeFileSync(join(scratch, "die"), "");
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", summary: "Fixed the redirect loop." });
      expect(ended[0]?.commits).toHaveLength(1);
      const [first, second] = readFileSync(join(scratch, "agent.log"), "utf8").trim().split("\n");
      const session = first?.match(/--session-id (\S+)/)?.[1];
      expect(second).toContain(`--resume ${session}`);
      expect(readFileSync(events, "utf8")).toContain("Fix mobile too");
      expect(readFileSync(join(folder, "turn-1.txt"), "utf8")).toContain("loops back to itself");
      expect(readFileSync(join(folder, "turn-2.txt"), "utf8")).toContain("Fix mobile too");
    });

    it("refuses to start when the user's own coding agent isn't installed, writing nothing", async () => {
      const { home, runner } = testComputer("commit", { claude: false });

      await expect(runner.handlers["coding.start"](START)).rejects.toThrow(DeviceRefused);
      await expect(runner.handlers["coding.start"](START)).rejects.toThrow(
        `Claude Code isn't installed on this ${COMPUTER}: Atlas runs the user's own Claude Code there and never installs it.`,
      );
      expect(existsSync(join(home, "Atlas"))).toBe(false);
    });

    it("refuses to start when git isn't installed, in words that name no reader, writing nothing", async () => {
      const { home, runner } = testComputer("commit", { missing: ["git"] });

      const starting = runner.handlers["coding.start"](START);

      await expect(starting).rejects.toBeInstanceOf(DeviceRefused);
      await expect(starting).rejects.toMatchObject({
        code: "not_found",
        message: `git isn't installed on this ${COMPUTER}, so the job didn't start: Atlas works in the repository with this ${COMPUTER}'s own git. Once git is installed, the job can start.`,
      });
      expect(existsSync(join(home, "Atlas"))).toBe(false);
    });

    it("starts without gh, saying up front that its branch is pushed but no pull request opened", async () => {
      const { runner } = testComputer("sleep", { missing: ["gh"] });

      const started = await runner.handlers["coding.start"](START);
      await runner.handlers["coding.stop"]({ job_id: JOB });

      expect(started).toMatchObject({
        state: "working",
        not_pushed: `GitHub's command-line tool (gh) isn't installed on this ${COMPUTER}, so unless the user installs it and signs in before the job ends, Atlas pushes its branch but opens no pull request.`,
      });
    });

    it("starts with gh signed out, saying up front that its branch is pushed but no pull request opened", async () => {
      const { runner } = testComputer("sleep", { signedOut: true });

      const started = await runner.handlers["coding.start"](START);
      await runner.handlers["coding.stop"]({ job_id: JOB });

      expect(started).toMatchObject({
        state: "working",
        not_pushed: `GitHub's command-line tool (gh) isn't signed in on this ${COMPUTER}, so unless the user signs in with \`gh auth login\` before the job ends, Atlas pushes its branch but opens no pull request.`,
      });
    });

    it("says nothing of gh for a job that opens no pull request: a new project", async () => {
      const { runner } = testComputer("sleep", { missing: ["gh"] });

      const started = await runner.handlers["coding.start"]({ ...START, repo: null });
      await runner.handlers["coding.stop"]({ job_id: JOB });

      expect(started.state).toBe("working");
      expect(started.not_pushed).toBeUndefined();
    });

    it.each([
      ["on GitHub", "github", true],
      ["elsewhere", "other", false],
      ["with no remote", "none", false],
    ] as const)(
      "says up front, without gh, that a Project folder's job opens no pull request only for an origin %s",
      async (_where, project, said) => {
        const { runner } = testComputer("sleep", { missing: ["gh"], project });

        const started = await runner.handlers["coding.start"](IN_PROJECT);
        await runner.handlers["coding.stop"]({ job_id: JOB });

        expect(started.not_pushed !== undefined).toBe(said);
      },
    );

    it("says nothing of gh while it is installed", async () => {
      const { runner } = testComputer("sleep");

      const started = await runner.handlers["coding.start"](START);
      await runner.handlers["coding.stop"]({ job_id: JOB });

      expect(started.not_pushed).toBeUndefined();
    });

    it("names this computer, never a Mac off a Mac, for a job it doesn't have", async () => {
      const { runner } = testComputer("commit");

      await expect(
        runner.handlers["coding.status"]({ job_id: "job-ffffffffffffffff" }),
      ).rejects.toThrow(`This ${COMPUTER} has no coding job with that id.`);
    });

    it("writes its transcript into its folder for a dump", async () => {
      const { home, runner, ended } = testComputer();
      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const dumped = await runner.handlers["coding.dump"]({ job_id: JOB });

      expect(dumped.path).toBe(`~/Atlas/coding-jobs/${JOB}/transcript.jsonl`);
      const written = readFileSync(join(home, "Atlas", "coding-jobs", JOB, "transcript.jsonl"));
      expect(dumped.bytes).toBe(written.length);
    });

    it("answers the user's own coding agent's messages for its Open view while it works and after it ends", async () => {
      const { home, runner, ended } = testComputer("slow");
      const events = join(home, "Atlas", "coding-jobs", JOB, "events.jsonl");
      await expect(runner.handlers["coding.transcript"]({ job_id: JOB })).rejects.toThrow(
        DeviceRefused,
      );
      await runner.handlers["coding.start"](START);
      await until(() => existsSync(events) && readFileSync(events, "utf8").includes("isReplay"));

      const working = await runner.handlers["coding.transcript"]({ job_id: JOB });
      await runner.handlers["coding.reply"]({ job_id: JOB, prompt: "Just fix it", mode: "steer" });
      await until(() => ended.length === 1);
      const done = await runner.handlers["coding.transcript"]({ job_id: JOB });

      expect(working).toEqual({
        job_id: JOB,
        entries: [{ role: "user", text: START.prompt, tools: [] }],
        cut: false,
      });
      expect(done.entries).toEqual([
        { role: "user", text: START.prompt, tools: [] },
        { role: "user", text: "Just fix it", tools: [] },
        { role: "assistant", text: "Fixed the redirect loop.", tools: [] },
      ]);
    });

    it("steers Claude Code's running turn in the same process, and its result is the job's", async () => {
      const { home, scratch, runner, ended } = testComputer("slow");
      const events = join(home, "Atlas", "coding-jobs", JOB, "events.jsonl");
      await runner.handlers["coding.start"](START);
      await until(() => existsSync(events) && readFileSync(events, "utf8").includes("isReplay"));

      await runner.handlers["coding.reply"]({ job_id: JOB, prompt: "Just fix it", mode: "steer" });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", summary: "Fixed the redirect loop." });
      expect(ended[0]?.commits).toHaveLength(1);
      // One process took both: one start, the steer echoed inside the first turn.
      expect(readFileSync(join(scratch, "agent.log"), "utf8").trim().split("\n")).toHaveLength(1);
      const said = readFileSync(events, "utf8")
        .trim()
        .split("\n")
        .map((line) => JSON.parse(line));
      const kinds = said.map((each) => (each.isReplay ? "echo" : each.type));
      expect(kinds.filter((kind) => kind === "echo")).toHaveLength(2);
      expect(kinds.filter((kind) => kind === "result")).toHaveLength(1);
    });

    it("interrupts Claude Code's turn and the same process takes the follow-up", async () => {
      const { home, scratch, runner, ended } = testComputer("slow");
      const events = join(home, "Atlas", "coding-jobs", JOB, "events.jsonl");
      await runner.handlers["coding.start"](START);
      await until(() => existsSync(events) && readFileSync(events, "utf8").includes("isReplay"));

      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Stop and fix only the footer",
        mode: "interrupt",
      });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done" });
      expect(readFileSync(join(scratch, "agent.log"), "utf8").trim().split("\n")).toHaveLength(1);
      const said = readFileSync(events, "utf8");
      expect(said).toContain('"subtype": "error_during_execution"');
      expect(said).toContain("Stop and fix only the footer");
    });

    it("runs Claude Code on the model the user named and shows it the images as images", async () => {
      const { scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"]({
        ...START,
        model: "claude-opus-5-5",
        attachments: [{ name: "shot.png", data: PNG.toString("base64"), image: true }],
      });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done" });
      expect(readFileSync(join(scratch, "agent.log"), "utf8")).toContain("--model claude-opus-5-5");
      expect(readFileSync(join(scratch, "shown.log"), "utf8").trim()).toBe("1");
    });

    it("runs Codex's app server on the model the user named, its images as images", async () => {
      const { scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"]({
        ...START,
        agent: "codex",
        model: "gpt-5.5",
        attachments: [{ name: "shot.png", data: PNG.toString("base64"), image: true }],
      });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", summary: "Fixed the redirect loop." });
      const log = readFileSync(join(scratch, "agent.log"), "utf8");
      expect(log).toContain("app-server");
      expect(log).toContain("thread/start model=gpt-5.5 sandbox=danger-full-access");
      expect(readFileSync(join(scratch, "shown.log"), "utf8").trim()).toBe("1");
    });

    it("signs the user's Codex in with the key in their environment, in memory alone, when it keeps no sign-in", async () => {
      for (const name of ["CODEX_API_KEY", "OPENAI_API_KEY"]) {
        const key = `sk-proj-stand-in-${name}-0123456789`;
        const { home, scratch, runner, ended, commands } = testComputer("commit", {
          env: { [name]: key, FAKE_USER_KEY: key },
        });

        await runner.handlers["coding.start"]({ ...START, agent: "codex" });
        await until(() => ended.length === 1);

        expect(ended[0], name).toMatchObject({
          state: "done",
          summary: "Fixed the redirect loop.",
        });
        const log = readFileSync(join(scratch, "agent.log"), "utf8");
        expect(log).toContain('app-server -c cli_auth_credentials_store="ephemeral"');
        expect(log).toContain("login by the user's key");
        expect(existsSync(join(home, ".codex", "auth.json"))).toBe(false);
        const folder = join(home, "Atlas", "coding-jobs", JOB);
        for (const file of files(folder)) {
          expect(readFileSync(join(folder, file), "utf8"), file).not.toContain(key);
        }
        expect(commands.join("\n")).not.toContain(key);
      }
    });

    it("keeps the user's Codex on its kept sign-in, a key in their environment notwithstanding", async () => {
      const { home, scratch, runner, ended } = testComputer("commit", {
        env: { CODEX_API_KEY: "sk-proj-stand-in-0123456789" },
      });
      mkdirSync(join(home, ".codex"));
      writeFileSync(join(home, ".codex", "auth.json"), "{}");

      await runner.handlers["coding.start"]({ ...START, agent: "codex" });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done" });
      const log = readFileSync(join(scratch, "agent.log"), "utf8");
      expect(log).not.toContain("ephemeral");
      expect(log).not.toContain("login by");
    });

    it("gives Atlas's coding agent the user's named secrets only in its environment", async () => {
      const noted = mkdtempSync(join(tmpdir(), "atlas-coding-secret-"));
      const wrapper = join(noted, "opencode");
      writeFileSync(
        wrapper,
        `#!/bin/sh\necho "$STRIPE_TEST_KEY" >> ${JSON.stringify(join(noted, "seen"))}\nexec ${JSON.stringify(OPENCODE)} "$@"\n`,
      );
      chmodSync(wrapper, 0o755);
      const { home, runner, ended, commands } = testComputer("commit", { openCode: wrapper });
      const relay = { base_url: "https://atlas.example.com/model-relay/dana/v1", token: "t-1" };

      await runner.handlers["coding.start"]({
        ...START,
        agent: "atlas",
        relay,
        secrets: { STRIPE_TEST_KEY: "sk_test_dana0123456789" },
      });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done" });
      expect(readFileSync(join(noted, "seen"), "utf8").trim()).toBe("sk_test_dana0123456789");
      expect(commands.join("\n")).not.toContain("sk_test_dana");
      const folder = join(home, "Atlas", "coding-jobs", JOB);
      for (const path of files(folder).filter((each) => !each.startsWith("repo/.git/"))) {
        expect(readFileSync(join(folder, path), "utf8")).not.toContain("sk_test_dana");
      }
    });

    it("tells a job Atlas quitting cut short as failed when Atlas starts again", async () => {
      const { home, runner } = testComputer("sleep");
      await runner.handlers["coding.start"](START);
      await until(() => runner.busy());
      runner.stopAll();

      const told: CodingJobOnTheMac[] = [];
      const reopened = localCodingJobs({
        home,
        shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
        env: {},
        openCode: () => Promise.reject(new Error("not in this test")),
        offLimits: () => false,
        ended: (job) => told.push(job),
      });
      runners.push(reopened);
      reopened.tellAgain();

      expect(told).toHaveLength(1);
      expect(told[0]).toMatchObject({ job_id: JOB, state: "failed" });
      expect(told[0]?.error).toContain("quit");
    });
  },
);
