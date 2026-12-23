// What a coding job on this Mac can't reach through the app around its box.
import {
  chmodSync,
  existsSync,
  lstatSync,
  mkdirSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { randomBytes } from "node:crypto";
import { createServer } from "node:http";
import { join } from "node:path";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { jobTemp, makeTemp, removeTemp } from "../../src/main/coding-jobs/box";
import { readText } from "../../src/main/coding-jobs/turn";
import { answerer } from "../../src/main/device/asks";
import { sigkill } from "../../src/main/mac-commands/family";
import { isRecord } from "../../src/shared/narrow";
import {
  boxed,
  BRANCH,
  childOfAJobAtlasQuit,
  COMPUTER,
  JOB,
  testComputer,
  outside,
  STANDS_IN_FOR_A_MAC,
  START,
  stopRunners,
  until,
} from "./coding-jobs-mac";
import { stillRunning } from "./processes";

afterEach(stopRunners);

describe.runIf(STANDS_IN_FOR_A_MAC)("a coding job on this Mac", { timeout: 30_000 }, () => {
  it("gives every command a short environment: none of the user's exported keys but its own agent's", async () => {
    const { scratch, runner, ended } = testComputer("environment", {
      env: {
        AWS_SECRET_ACCESS_KEY: "AWS-SECRET",
        NPM_TOKEN: "NPM-SECRET",
        OPENAI_API_KEY: "OPENAI-SECRET",
        ANTHROPIC_API_KEY: "the-user's-own-claude-key",
        LANG: "en_GB.UTF-8",
      },
    });

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    const seen = readFileSync(join(scratch, "env.txt"), "utf8");
    rmSync(join(scratch, "env.txt"));
    expect(ended[0]?.state).toBe("done");
    expect(seen).not.toMatch(/AWS-SECRET|NPM-SECRET|OPENAI-SECRET|GH-SECRET|SSH_AUTH_SOCK/);
    expect(seen).toContain("ANTHROPIC_API_KEY=the-user's-own-claude-key");
    expect(seen).toContain("LANG=en_GB.UTF-8");
  });

  it("keeps the job's temporary files in a short folder of its own, open to the user alone", async () => {
    const { scratch, temps, runner, ended } = testComputer("environment");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    const seen = readFileSync(join(scratch, "env.txt"), "utf8");
    rmSync(join(scratch, "env.txt"));
    const temp = join(temps, "atlas-0123456789ab");
    expect(seen.split("\n")).toContain(`TMPDIR=${temp}`);
    expect(ended[0]?.state).toBe("done");
    expect(lstatSync(temp).mode & 0o777).toBe(0o700);
  });

  it.each([
    ["in the same run of Atlas", false],
    ["after Atlas started again", true],
  ])(
    "keeps what a turn left in the job's temporary folder for its follow-up %s",
    async (_when, restart) => {
      const { home, runner, reopen, ended } = testComputer("venv");
      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const later = restart ? reopen() : runner;
      await later.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Run the tests again",
        mode: "queue",
      });
      await until(() => ended.length === 2);

      const venv = join(home, "Atlas", "coding-jobs", JOB, "state", "venv.txt");
      expect(ended.map((each) => each.state)).toEqual(["done", "done"]);
      expect(readFileSync(venv, "utf8").trim().split("\n")).toEqual(["made", "found"]);
    },
  );

  it("names each job's temporary folder in the shared /tmp by its id, short enough for a Unix socket in it", () => {
    // On a Mac, /tmp is a link to /private/tmp, which the box's profile names.
    const shared = process.platform === "darwin" ? "/private/tmp" : "/tmp";
    expect(jobTemp(JOB)).toBe(`${shared}/atlas-0123456789ab`);
    expect(`${jobTemp(JOB)}/pymp-abcdefgh/listener-abcdefgh`.length).toBeLessThan(104);
  });

  it("makes the job's temporary folder where this computer has one, open to the user alone", () => {
    const temp = jobTemp(`job-${randomBytes(6).toString("hex")}`);
    try {
      makeTemp(temp);
      expect(lstatSync(temp).mode & 0o777).toBe(0o700);
    } finally {
      removeTemp(temp);
    }
    expect(existsSync(temp)).toBe(false);
  });

  it("keeps the job's temporary folder past a Stop, for a follow-up to start it again", async () => {
    const { scratch, temps, runner, ended } = testComputer("sleep");
    const temp = join(temps, "atlas-0123456789ab");
    await runner.handlers["coding.start"](START);
    await until(() => existsSync(join(scratch, "child.pid")));
    writeFileSync(join(temp, "left.txt"), "");

    await runner.handlers["coding.stop"]({ job_id: JOB });

    expect(ended.map((each) => each.state)).toEqual(["stopped"]);
    expect(existsSync(join(temp, "left.txt"))).toBe(true);
  });

  it("keeps the job's temporary folder when Atlas quits while the job works", async () => {
    const { scratch, temps, runner } = testComputer("sleep");
    const temp = join(temps, "atlas-0123456789ab");
    await runner.handlers["coding.start"](START);
    await until(() => existsSync(join(scratch, "child.pid")));
    writeFileSync(join(temp, "left.txt"), "");

    runner.stopAll();

    expect(existsSync(join(temp, "left.txt"))).toBe(true);
  });

  it.each([
    ["a link", (temp: string) => symlinkSync(outside, temp)],
    [
      "a folder others can open",
      (temp: string) => {
        mkdirSync(temp);
        chmodSync(temp, 0o755);
      },
    ],
  ])(
    "won't start when its temporary folder's place already holds %s, which it leaves as it is",
    async (_what, plant) => {
      const { temps, runner, ended } = testComputer();
      const temp = join(temps, "atlas-0123456789ab");
      plant(temp);
      const planted = lstatSync(temp);

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]?.state).toBe("failed");
      expect(ended[0]?.error).toMatch(/temporary folder/);
      expect(ended[0]?.error).not.toContain("0123456789ab");
      expect(ended[0]?.commits ?? []).toEqual([]);
      const left = lstatSync(temp);
      expect([left.ino, left.mode]).toEqual([planted.ino, planted.mode]);
    },
  );

  it("keeps the model relay's token out of the box, and its running agent's calls carry the newest one the engine sent", async () => {
    const relay = await fakeRelay();
    const { scratch, runner, ended, commands } = testComputer();
    const start = { ...START, agent: "atlas" as const, prompt: "SLOW: take your time" };

    await runner.handlers["coding.start"]({
      ...start,
      relay: { base_url: `${relay.url}/v1`, token: "first-secret-token", wire: "responses" },
    });
    await until(() => existsSync(join(scratch, "opencode.json")));
    const config: unknown = JSON.parse(readFileSync(join(scratch, "opencode.json"), "utf8"));
    const baseURL = String(providerSettings(config)["baseURL"]);
    const given = readFileSync(join(scratch, "token.log"), "utf8").trim();
    const call = (key: string) =>
      fetch(`${baseURL}/responses`, {
        method: "POST",
        headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
        body: JSON.stringify({ input: "hello" }),
      });

    const first = await call(given);
    await runner.handlers["coding.reply"]({
      job_id: START.job_id,
      prompt: "Fix mobile too",
      mode: "queue",
      relay: { base_url: `${relay.url}/v1`, token: "fresh-secret-token", wire: "responses" },
    });
    const second = await call(given);
    const stranger = await call("someone-else");
    await runner.handlers["coding.stop"]({ job_id: START.job_id });
    relay.close();

    expect(baseURL).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/);
    expect(given).not.toContain("secret-token");
    expect([first.status, await first.text()]).toEqual([200, "data: answered\n\n"]);
    expect(second.status).toBe(200);
    expect(stranger.status).toBe(401);
    expect(relay.seen).toEqual([
      {
        path: "/v1/responses",
        authorization: "Bearer first-secret-token",
        body: '{"input":"hello"}',
      },
      {
        path: "/v1/responses",
        authorization: "Bearer fresh-secret-token",
        body: '{"input":"hello"}',
      },
    ]);
    expect(commands.join("\n")).not.toContain("secret-token");
    expect(ended.map((each) => each.state)).toEqual(["stopped"]);
  });

  it.each(["claude_code", "atlas"] as const)(
    "takes a follow-up told as its turn ends (%s) in one more turn before it ends, never lost",
    async (agent) => {
      const gate = join(outside, `gh-gate-${agent}`);
      writeFileSync(gate, "");
      const { scratch, runner, ended } = testComputer("commit", { env: { FAKE_GH_GATE: gate } });
      const relay = {
        base_url: "https://atlas.example.com/v1",
        token: "a-token",
        wire: "responses" as const,
      };

      await runner.handlers["coding.start"]({
        ...START,
        agent,
        relay: agent === "atlas" ? relay : null,
      });
      await until(() => existsSync(join(scratch, "gh.log")));
      const answered = await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "And the footer",
        relay: agent === "atlas" ? relay : null,
        mode: "queue",
      });
      rmSync(gate);
      await until(() => ended.length === 1);
      await new Promise((resolve) => setTimeout(resolve, 500));

      expect(answered.state).toBe("working");
      expect(ended).toHaveLength(1);
      expect(ended[0]?.state).toBe("done");
      expect(ended[0]?.commits).toHaveLength(2);
      expect(ended[0]?.pr_url).toBe("https://github.com/acme/site/pull/7");
    },
  );

  it("refuses a follow-up out loud while it is being stopped", async () => {
    const { scratch, runner, ended } = testComputer("sleep");
    await runner.handlers["coding.start"](START);
    await until(() => existsSync(join(scratch, "child.pid")));

    const stopping = runner.handlers["coding.stop"]({ job_id: JOB });
    const followUp = runner.handlers["coding.reply"]({
      job_id: JOB,
      prompt: "And the footer",
      mode: "queue",
    });

    await expect(followUp).rejects.toThrow(/being stopped/);
    expect((await stopping).state).toBe("stopped");
    expect(ended.map((each) => each.state)).toEqual(["stopped"]);
  });
});

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "what a coding job on this Mac says",
  { timeout: 30_000 },
  () => {
    it("says a failure of Atlas's coding agent in plain words, naming no program, route or id", async () => {
      const { runner, ended } = testComputer("commit", { openCode: "/usr/bin/false" });

      await runner.handlers["coding.start"]({
        ...START,
        agent: "atlas",
        relay: { base_url: "https://atlas.example.com/v1", token: "t", wire: "responses" },
      });
      await until(() => ended.length === 1);

      expect(ended[0]?.state).toBe("failed");
      expect(ended[0]?.error).toMatch(/^Atlas's coding agent /);
      expect(ended[0]?.error).not.toMatch(/OpenCode|\/api|job-|It wrote/);
    });

    it("names no job id in the pull request it opens", async () => {
      const { scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const gh = readText(join(scratch, "gh.log"));
      expect(gh).toContain(`Made by a coding job Atlas ran on the user's ${COMPUTER}.`);
      expect(gh).not.toContain(`(${JOB})`);
    });
  },
);

describe.runIf(STANDS_IN_FOR_A_MAC)("a coding job's Stop on this Mac", { timeout: 30_000 }, () => {
  // A process that left the job's group is found by macOS's lsof with launchd as its parent
  // (`strays.ts`), which CI's Linux hasn't.
  it.runIf(process.platform === "darwin")(
    "ends with the job a process it started that left its group and its parent",
    async () => {
      const { scratch, runner, ended } = testComputer("detach");
      await runner.handlers["coding.start"](START);
      await until(() => readText(join(scratch, "child.pid")).trim() !== "");
      const detached = Number(readText(join(scratch, "child.pid")));
      expect(await stillRunning(detached, 100)).toBe(true);

      const stopped = await runner.handlers["coding.stop"]({ job_id: JOB });

      expect(stopped.state).toBe("stopped");
      expect(await stillRunning(detached)).toBe(false);
      expect(ended.map((each) => each.state)).toEqual(["stopped"]);
    },
  );

  it.runIf(process.platform === "darwin")(
    "ends with a job that finishes what such a process started",
    async () => {
      const { scratch, runner, ended } = testComputer("detach-family");
      await runner.handlers["coding.start"](START);
      await until(() => readText(join(scratch, "child.pid")).trim() !== "");
      const child = Number(readText(join(scratch, "child.pid")));
      onTestFinished(() => sigkill(child));
      expect(await stillRunning(child, 100)).toBe(true);

      writeFileSync(join(scratch, "go"), "");
      await until(() => ended.length === 1);

      expect(await stillRunning(child)).toBe(false);
    },
  );

  it.runIf(process.platform === "darwin")(
    "leaves nothing such a process started when Atlas quits",
    async () => {
      const child = await childOfAJobAtlasQuit("detach-family");
      onTestFinished(() => sigkill(child));

      expect(await stillRunning(child)).toBe(false);
    },
  );

  it.runIf(process.platform === "darwin")(
    "ends with the job such a process working in the job's temporary folder",
    async () => {
      const { scratch, runner, ended } = testComputer("detach-temp");
      await runner.handlers["coding.start"](START);
      await until(() => readText(join(scratch, "child.pid")).trim() !== "");
      const detached = Number(readText(join(scratch, "child.pid")));
      expect(await stillRunning(detached, 100)).toBe(true);

      await runner.handlers["coding.stop"]({ job_id: JOB });

      expect(await stillRunning(detached)).toBe(false);
      expect(ended.map((each) => each.state)).toEqual(["stopped"]);
    },
  );

  it.runIf(process.platform === "darwin")(
    "stops a job that works past its time limit, saying so, with everything it started",
    async () => {
      vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"], shouldAdvanceTime: true });
      try {
        const { scratch, runner, ended } = testComputer("detach-late");
        await runner.handlers["coding.start"](START);
        await until(() => readText(join(scratch, "child.pid")).trim() !== "");
        const detached = Number(readText(join(scratch, "child.pid")));

        vi.advanceTimersByTime(24 * 60 * 60 * 1000);
        await until(() => ended.length === 1);

        expect(ended[0]?.state).toBe("failed");
        expect(ended[0]?.error).toMatch(/time limit of a day/);
        expect(await stillRunning(detached)).toBe(false);
        expect(runner.busy()).toBe(false);
      } finally {
        vi.useRealTimers();
      }
    },
  );

  it("takes the card's Stop with Commands switched off, and nothing else of a job", async () => {
    const { scratch, runner } = testComputer("sleep");
    const answer = answerer(() => [], runner.handlers);
    await runner.handlers["coding.start"](START);
    await until(() => existsSync(join(scratch, "child.pid")));

    const stopped = await answer({
      type: "ask",
      id: "a1",
      method: "coding.stop",
      params: { job_id: JOB },
    });
    const started = answer({ type: "ask", id: "a2", method: "coding.start", params: START });

    expect(stopped).toMatchObject({ job_id: JOB, state: "stopped" });
    await expect(started).rejects.toThrow(/Commands is switched off/);
  });

  it("is never told as the user's Stop when Atlas quits: its end says Atlas quit", async () => {
    const { home, runner, ended } = testComputer("sleep");
    await runner.handlers["coding.start"](START);
    await until(() => runner.busy());

    runner.stopAll();
    await new Promise((resolve) => setTimeout(resolve, 1000));

    const record = readText(join(home, "Atlas", "coding-jobs", JOB, "job.json"));
    expect(ended.map((each) => each.state)).not.toContain("stopped");
    expect(record).not.toContain('"state": "stopped"');
  });
});

describe.runIf(process.platform === "darwin")(
  "a coding job in its box on this Mac",
  { timeout: 30_000 },
  () => {
    it("can't have the app write outside through a link it put where the job's own files go, nor rewrite its record", async () => {
      const target = join(outside, "target");
      writeFileSync(target, "MINE");
      const { home, runner, ended } = testComputer("tamper", { box: boxed });

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);
      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "And the footer",
        mode: "queue",
      });
      await until(() => ended.length === 2);

      const folder = join(home, "Atlas", "coding-jobs", JOB);
      expect(readFileSync(target, "utf8")).toBe("MINE");
      expect(ended.map((each) => [each.state, each.branch])).toEqual([
        ["done", BRANCH],
        ["done", BRANCH],
      ]);
      for (const name of [
        "transcript.jsonl",
        "events.jsonl",
        "agent.log",
        "turn-2.txt",
        "job.json",
      ]) {
        expect(lstatSync(join(folder, name)).isFile(), name).toBe(true);
      }
      expect(readFileSync(join(folder, "job.json"), "utf8")).toContain(
        `"work_branch": "${BRANCH}"`,
      );
      rmSync(target);
    });
  },
);

async function fakeRelay(): Promise<{
  url: string;
  seen: { path: string; authorization: string; body: string }[];
  close(): void;
}> {
  const seen: { path: string; authorization: string; body: string }[] = [];
  const server = createServer((request, response) => {
    let body = "";
    request.on("data", (chunk: Buffer) => (body += chunk.toString()));
    request.on("end", () => {
      seen.push({
        path: request.url ?? "",
        authorization: request.headers.authorization ?? "",
        body,
      });
      response.writeHead(200, { "content-type": "text/event-stream" });
      response.end("data: answered\n\n");
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  const port = typeof address === "object" && address ? address.port : 0;
  return { url: `http://127.0.0.1:${port}`, seen, close: () => server.close() };
}

function providerSettings(config: unknown): Record<string, unknown> {
  const providers = isRecord(config) ? config["providers"] : undefined;
  const atlas = isRecord(providers) ? providers["atlas"] : undefined;
  const settings = isRecord(atlas) ? atlas["settings"] : undefined;
  return isRecord(settings) ? settings : {};
}
