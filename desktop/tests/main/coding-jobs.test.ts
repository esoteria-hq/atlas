// Coding jobs on this Mac, each in an Atlas folder of its own
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
import { existsSync, mkdirSync, readFileSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { join } from "node:path";
import { afterEach, describe, expect, it, onTestFinished } from "vitest";
import type { CodingRelay, CodingStartParams } from "../../src/contract/generated";
import { PROGRAMS } from "../../src/main/coding-jobs/programs";
import { foundBy } from "../../src/main/coding-jobs/user-tools";
import { sigkill } from "../../src/main/mac-commands/family";
import {
  BRANCH,
  childOfAJobAtlasQuit,
  files,
  git,
  JOB,
  testComputer,
  STANDS_IN_FOR_A_MAC,
  START,
  stopRunners,
  until,
} from "./coding-jobs-mac";
import { stillRunning } from "./processes";

afterEach(stopRunners);

describe.runIf(STANDS_IN_FOR_A_MAC)("coding jobs on this Mac", { timeout: 30_000 }, () => {
  it("clones into its own Atlas folder, pushes its Work branch, opens its pull request and tells the engine", async () => {
    const { home, scratch, github, runner, ended } = testComputer();

    const started = await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    const folder = join(home, "Atlas", "coding-jobs", JOB);
    expect(started).toMatchObject({
      job_id: JOB,
      state: "working",
      folder: `~/Atlas/coding-jobs/${JOB}`,
    });
    expect(git(join(folder, "repo"), "rev-parse", "--abbrev-ref", "HEAD")).toBe(BRANCH);
    const [end] = ended;
    expect(end).toMatchObject({
      job_id: JOB,
      state: "done",
      branch: BRANCH,
      summary: "Fixed the redirect loop.",
      pr_url: "https://github.com/acme/site/pull/7",
      not_pushed: null,
      transcript: `~/Atlas/coding-jobs/${JOB}/transcript.jsonl`,
    });
    expect(end?.commits?.map((each) => each.subject)).toEqual(["Fix the login loop"]);
    expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(end?.commits?.[0]?.sha);
    expect(git(github, "rev-parse", "refs/heads/main")).not.toBe(end?.commits?.[0]?.sha);
    const gh = readFileSync(join(scratch, "gh.log"), "utf8");
    expect(gh).toContain(`pr create --repo acme/site --head ${BRANCH} --title Fix the login loop`);
    const agent = readFileSync(join(scratch, "agent.log"), "utf8");
    expect(agent).toContain(
      "-p --input-format stream-json --output-format stream-json --verbose" +
        " --replay-user-messages --dangerously-skip-permissions --session-id",
    );
    expect(agent).toContain("--append-system-prompt Work only in this folder.");
    expect(readFileSync(join(folder, "transcript.jsonl"), "utf8")).toContain(
      "Fixed the redirect loop.",
    );
  });

  it("hands Atlas's coding agent a key of each run's own for its relay, never the token, on a command line or on disk", async () => {
    const { home, scratch, runner, ended, commands } = testComputer();
    const relay = { base_url: "https://atlas.example.com/model-relay/dana/v1" };

    await runner.handlers["coding.start"]({
      ...START,
      agent: "atlas",
      relay: { ...relay, token: "first-secret-token", wire: "responses" },
    });
    await until(() => ended.length === 1);
    await runner.handlers["coding.reply"]({
      job_id: JOB,
      prompt: "Fix mobile too",
      relay: { ...relay, token: "fresh-secret-token", wire: "responses" },
      mode: "queue",
    });
    await until(() => ended.length === 2);

    expect(ended.map((each) => each.state)).toEqual(["done", "done"]);
    const keys = readFileSync(join(scratch, "token.log"), "utf8").trim().split("\n");
    expect(keys).toHaveLength(2);
    expect(new Set(keys).size).toBe(2);
    expect(keys.join("\n")).not.toContain("secret-token");
    expect(commands.some((command) => command.includes("' serve --hostname 127.0.0.1"))).toBe(true);
    expect(commands.join("\n")).not.toContain("secret-token");
    const folder = join(home, "Atlas", "coding-jobs", JOB);
    const kept = files(folder).filter((path) => !path.startsWith("repo/.git/"));
    for (const path of kept) {
      expect(readFileSync(join(folder, path), "utf8")).not.toContain("secret-token");
    }
  });

  it("is refused, making nothing, where its box can't be made, and never runs unboxed", async () => {
    const refused = "Coding jobs on Linux run inside bubblewrap, which isn't installed.";
    const { home, runner, ended, commands } = testComputer("commit", {
      box: () => ({ around: () => ({ refused }), holdsAll: true }),
    });

    await expect(runner.handlers["coding.start"](START)).rejects.toThrow(refused);

    expect(existsSync(join(home, "Atlas"))).toBe(false);
    expect(commands).toEqual([]);
    expect(ended).toEqual([]);
  });

  it("writes nothing outside its folder", async () => {
    const { home, runner, ended } = testComputer();
    writeFileSync(join(home, "notes.md"), "mine");
    const before = files(home);

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    const mine = `Atlas/coding-jobs/${JOB}/`;
    expect(files(home).filter((path) => !path.startsWith(mine))).toEqual(before);
    expect(files(home).some((path) => path.startsWith(`${mine}repo/`))).toBe(true);
  });

  it("is stopped with its coding agent's whole process group, and says so", async () => {
    const { scratch, runner, ended } = testComputer("sleep");

    await runner.handlers["coding.start"](START);
    await until(() => existsSync(join(scratch, "child.pid")));
    const child = Number(readFileSync(join(scratch, "child.pid"), "utf8"));
    expect(await stillRunning(child, 100)).toBe(true);

    const stopped = await runner.handlers["coding.stop"]({ job_id: JOB });

    expect(stopped.state).toBe("stopped");
    expect(await stillRunning(child)).toBe(false);
    expect(ended.map((each) => each.state)).toEqual(["stopped"]);
    expect(runner.busy()).toBe(false);
  });

  it("leaves nothing its coding agent ran in a process group of its own when Atlas quits", async () => {
    const child = await childOfAJobAtlasQuit("apart");
    onTestFinished(() => sigkill(child));

    expect(await stillRunning(child)).toBe(false);
  });

  const THIRD = "job-0123456789abcdef0123456b";
  const startJob = (runner: ReturnType<typeof testComputer>["runner"], jobId: string) =>
    runner.handlers["coding.start"]({ ...START, job_id: jobId, work_branch: `atlas/${jobId}` });
  const runningTwo = async (runner: ReturnType<typeof testComputer>["runner"]) => {
    const second = "job-0123456789abcdef0123456a";
    for (const jobId of [JOB, second])
      expect((await startJob(runner, jobId)).state).toBe("working");
    return [JOB, second] as const;
  };
  const stateOf = async (runner: ReturnType<typeof testComputer>["runner"], jobId: string) =>
    (await runner.handlers["coding.status"]({ job_id: jobId })).state;

  it("takes a start past the jobs it runs at once, which waits its turn and starts by itself when one ends", async () => {
    const { home, runner, ended } = testComputer("sleep");
    const [first, second] = await runningTwo(runner);

    const waiting = await startJob(runner, THIRD);

    expect(waiting).toMatchObject({ job_id: THIRD, state: "waiting" });
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(await stateOf(runner, THIRD)).toBe("waiting");
    expect(existsSync(join(home, "Atlas", "coding-jobs", THIRD, "repo"))).toBe(false);
    await runner.handlers["coding.stop"]({ job_id: first });
    let state = await stateOf(runner, THIRD);
    const deadline = Date.now() + 15_000;
    while (state !== "working" && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 50));
      state = await stateOf(runner, THIRD);
    }
    expect(state).toBe("working");
    await until(() => existsSync(join(home, "Atlas", "coding-jobs", THIRD, "repo", ".git")));
    expect(await stateOf(runner, second)).toBe("working");
    expect(ended.map((each) => each.job_id)).toEqual([first]);
  });

  it("never starts a job stopped while it waits", async () => {
    const { home, runner, ended } = testComputer("sleep");
    const [first] = await runningTwo(runner);
    expect((await startJob(runner, THIRD)).state).toBe("waiting");

    const stopped = await runner.handlers["coding.stop"]({ job_id: THIRD });

    expect(stopped.state).toBe("stopped");
    await runner.handlers["coding.stop"]({ job_id: first });
    await new Promise((resolve) => setTimeout(resolve, 500));
    expect(await stateOf(runner, THIRD)).toBe("stopped");
    expect(existsSync(join(home, "Atlas", "coding-jobs", THIRD, "repo"))).toBe(false);
    expect(ended.map((each) => [each.job_id, each.state])).toEqual([
      [THIRD, "stopped"],
      [first, "stopped"],
    ]);
  });

  it("ends at once, its key refused, when Claude Code would retry for minutes", async () => {
    const { scratch, runner, ended } = testComputer("refused");

    await runner.handlers["coding.start"](START);
    await until(() => existsSync(join(scratch, "child.pid")));
    const child = Number(readFileSync(join(scratch, "child.pid"), "utf8"));
    await until(() => ended.length === 1, 10_000);

    expect(ended[0]).toMatchObject({
      state: "failed",
      trouble: "bad_key",
      error: "Anthropic refused the Claude API key.",
    });
    expect(await stillRunning(child)).toBe(false);
    expect(runner.busy()).toBe(false);
  });

  it("says what the coding agent wrote when it failed without saying why", async () => {
    const { runner, ended } = testComputer("crash");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    expect(ended[0]).toMatchObject({ state: "failed", trouble: null });
    expect(ended[0]?.error).toContain("It wrote: claude: the program crashed");
  });

  it("tells its end again after each hello until the engine heard it", async () => {
    const { runner, ended } = testComputer();
    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    runner.tellAgain();
    expect(ended.length).toBe(2);
    runner.heard(JOB);
    runner.tellAgain();
    expect(ended.length).toBe(2);
  });
});

describe("Atlas's coding agent's job on this Mac", { timeout: 30_000 }, () => {
  const ATLAS: CodingStartParams = {
    ...START,
    agent: "atlas",
    relay: {
      base_url: "https://atlas.example.com/model-relay/dana/v1",
      token: "t",
      wire: "responses",
    },
  };
  const folder = (home: string) => join(home, "Atlas", "coding-jobs", JOB);
  const kinds = (home: string) =>
    readFileSync(join(folder(home), "transcript.jsonl"), "utf8")
      .trim()
      .split("\n")
      .map((line) => (JSON.parse(line) as { type: string }).type);

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "takes a steer at its next step, so its one turn changes course, and its end carries its change counts and artifacts",
    async () => {
      const { home, scratch, github, runner, ended } = testComputer();

      const started = await runner.handlers["coding.start"]({ ...ATLAS, prompt: "Work SLOW" });
      await until(() => existsSync(join(scratch, "opencode.pid")));
      const steered = await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Fix the footer instead\nSHOT footer.png",
        mode: "steer",
      });
      await until(() => ended.length === 1);

      expect([started.state, steered.state]).toEqual(["working", "working"]);
      const [end] = ended;
      expect(end?.state).toBe("done");
      expect(end?.commits?.map((each) => each.subject)).toEqual(["Fix the footer instead"]);
      expect(end?.changes).toEqual({ added: 1, removed: 0, files: 1 });
      expect(end?.artifacts).toEqual([
        {
          path: `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/footer.png`,
          kind: "image",
          bytes: 12,
        },
      ]);
      expect(end?.summary).toContain("agent atlas;");
      expect(end?.summary).toContain(
        'told "You are Atlas\'s coding agent.\\n\\nWork only in this folder."',
      );
      expect(kinds(home)).toEqual(["user", "user", "assistant", "idle"]);
      expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(end?.commits?.[0]?.sha);
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "says how far it got while it works: its change counts and every artifact saved so far",
    async () => {
      const { home, scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"]({ ...ATLAS, prompt: "Work SLOW" });
      await until(() => existsSync(join(scratch, "opencode.pid")));
      const repository = join(folder(home), "repo");
      mkdirSync(join(repository, "atlas-artifacts"));
      writeFileSync(join(repository, "atlas-artifacts", "before.png"), "png");
      writeFileSync(join(repository, "atlas-artifacts", "notes.txt"), "not an artifact");
      writeFileSync(join(repository, "login.py"), "redirect_once()\nlog()\n");
      const asked = await runner.handlers["coding.status"]({ job_id: JOB });
      const working = await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Carry on SLOW",
        mode: "queue",
      });
      await runner.handlers["coding.stop"]({ job_id: JOB });

      expect(asked).toEqual(working);
      expect(await runner.handlers["coding.status"]({ job_id: JOB })).toMatchObject({
        state: "stopped",
      });
      expect(working).toMatchObject({
        state: "working",
        changes: { added: 2, removed: 1, files: 1 },
        artifacts: [
          {
            path: `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/before.png`,
            kind: "image",
            bytes: 3,
          },
        ],
      });
      expect(ended.map((each) => each.state)).toEqual(["stopped"]);
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "keeps each screenshot an earlier turn's summary named at the end of a later turn, once, until it's gone",
    async () => {
      const { home, runner, ended } = testComputer();
      const saved = join(folder(home), "repo", "atlas-artifacts");
      const shots = (end: number) =>
        ended[end]?.artifacts?.map((each) => each.path.slice(each.path.lastIndexOf("/") + 1));
      const turn = async (prompt: string) => {
        const before = ended.length;
        const relay = ATLAS.relay;
        await runner.handlers["coding.reply"]({
          job_id: JOB,
          prompt,
          ...(relay !== undefined && { relay }),
          mode: "queue",
        });
        await until(() => ended.length === before + 1);
      };

      await runner.handlers["coding.start"]({
        ...ATLAS,
        prompt: "Fix the heading\nSHOT heading.png",
      });
      await until(() => ended.length === 1);
      await turn("Fix the footer\nSHOT footer.png");
      await turn("Fix the heading again\nSHOT heading.png");
      rmSync(join(saved, "footer.png"));
      await turn("Tidy up");

      expect(ended.map((each) => each.state)).toEqual(["done", "done", "done", "done"]);
      expect(shots(0)).toEqual(["heading.png"]);
      expect(shots(1)).toEqual(["heading.png", "footer.png"]);
      expect(shots(2)).toEqual(["footer.png", "heading.png"]);
      expect(shots(3)).toEqual(["heading.png"]);
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "keeps the screenshots its earlier turns named when Atlas quit during a later one",
    async () => {
      const { home, runner, reopen, ended } = testComputer();
      const record = join(folder(home), "job.json");
      await runner.handlers["coding.start"]({
        ...ATLAS,
        prompt: "Fix the heading\nSHOT heading.png",
      });
      await until(() => ended.length === 1);
      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Carry on SLOW",
        ...(ATLAS.relay !== undefined && { relay: ATLAS.relay }),
        mode: "queue",
      });
      await until(() => JSON.parse(readFileSync(record, "utf8")).end === null);
      // What's on disk the moment Atlas quits: this runner, unlike a quit app, goes on to end the
      // turn.
      const asAtlasQuit = readFileSync(record, "utf8");
      runner.stopAll();
      await until(() => ended.length === 2);
      writeFileSync(record, asAtlasQuit);

      const status = await reopen().handlers["coding.status"]({ job_id: JOB });

      expect(status).toMatchObject({ state: "failed" });
      expect(status.error).toContain("quit while the job worked");
      expect(status.artifacts?.map((each) => each.path)).toEqual([
        `~/Atlas/coding-jobs/${JOB}/repo/atlas-artifacts/heading.png`,
      ]);
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "keeps the twelve newest pictures its summary names, in the order they were saved",
    async () => {
      const { home, scratch, runner, ended } = testComputer();
      const names = [..."abcdefghijklm"].map((letter) => `shot-${letter}.png`);

      await runner.handlers["coding.start"]({ ...ATLAS, prompt: "Work SLOW" });
      await until(() => existsSync(join(scratch, "opencode.pid")));
      const saved = join(folder(home), "repo", "atlas-artifacts");
      mkdirSync(saved);
      names.forEach((name, older) => {
        writeFileSync(join(saved, name), "png");
        utimesSync(join(saved, name), 1_000_000 - older, 1_000_000 - older);
      });
      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: `Show them\nSAY ${names.join(" ")}`,
        mode: "steer",
      });
      await until(() => ended.length === 1);

      expect(ended[0]?.state).toBe("done");
      expect(
        ended[0]?.artifacts?.map((each) => each.path.slice(each.path.lastIndexOf("/") + 1)),
      ).toEqual([..."lkjihgfedcba"].map((letter) => `shot-${letter}.png`));
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "answers its messages and steps for its Open view, read live from OpenCode while it works and as kept after",
    async () => {
      const { scratch, runner, ended } = testComputer();
      const read = () => runner.handlers["coding.transcript"]({ job_id: JOB });

      await runner.handlers["coding.start"]({ ...ATLAS, prompt: "Work SLOW" });
      await until(() => existsSync(join(scratch, "opencode.pid")));
      let working = await read();
      const deadline = Date.now() + 15_000;
      while (working.entries.length === 0) {
        if (Date.now() > deadline) throw new Error("it never read the job's first message");
        await new Promise((resolve) => setTimeout(resolve, 50));
        working = await read();
      }
      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Fix the footer instead",
        mode: "steer",
      });
      await until(() => ended.length === 1);
      const done = await read();

      expect(working).toEqual({
        job_id: JOB,
        entries: [{ role: "user", text: "Work SLOW", tools: [] }],
        cut: false,
      });
      expect(done.entries).toMatchObject([
        { role: "user", text: "Work SLOW", tools: [] },
        { role: "user", text: "Fix the footer instead", tools: [] },
        {
          role: "assistant",
          text: expect.stringMatching(/^Committed change-\d+\.txt\./),
          // A step says what it acted on, from its own input: its command, the job's repository
          // written from the repository, so no job folder or id shows.
          tools: [
            {
              tool: "shell",
              status: "completed",
              title: expect.stringMatching(
                /^cd \. && echo done > change-\d+\.txt && git add change-\d+\.txt && git commit -qm 'Fix the footer instead'$/,
              ),
            },
          ],
        },
      ]);
    },
  );

  it("titles the user's own coding agents' steps by what they acted on: Claude Code's command and file, not its description", () => {
    const lines = [
      {
        type: "assistant",
        message: {
          id: "msg_1",
          content: [
            {
              type: "tool_use",
              id: "toolu_1",
              name: "Bash",
              input: { command: "pytest -q", description: "Run the tests" },
            },
            {
              type: "tool_use",
              id: "toolu_2",
              name: "Edit",
              input: { file_path: "/work/repo/src/app.py", old_string: "a", new_string: "b" },
            },
          ],
        },
      },
    ];

    const [reply] = PROGRAMS.claude_code.entries(lines);

    expect((reply?.tools ?? []).map((step) => [step.tool, step.title])).toEqual([
      ["Bash", "pytest -q"],
      ["Edit", "/work/repo/src/app.py"],
    ]);
  });

  const throughTheRelay = async (
    relay: (engine: string) => CodingRelay,
    call: (baseURL: string, key: string) => Promise<Response>,
  ) => {
    const calls: { path?: string; key?: string; other?: string; body: string }[] = [];
    const engine = createServer((request, response) => {
      let body = "";
      request.on("data", (chunk: Buffer) => (body += chunk.toString()));
      request.on("end", () => {
        const { authorization: key, "x-api-key": other } = request.headers;
        calls.push({
          ...(request.url !== undefined && { path: request.url }),
          ...(key !== undefined && { key }),
          ...(other ? { other: String(other) } : {}),
          body,
        });
        response.writeHead(200, { "content-type": "text/event-stream" }).end("data: [DONE]\n\n");
      });
    });
    await new Promise<void>((resolve) => engine.listen(0, "127.0.0.1", resolve));
    const address = engine.address();
    const engineUrl = `http://127.0.0.1:${typeof address === "object" && address ? address.port : 0}`;
    try {
      const { scratch, runner } = testComputer("commit", { engine: engineUrl });
      await runner.handlers["coding.start"]({
        ...ATLAS,
        prompt: "Work SLOW",
        relay: relay(engineUrl),
      });
      await until(() => existsSync(join(scratch, "opencode.json")));
      const config = JSON.parse(readFileSync(join(scratch, "opencode.json"), "utf8")) as {
        providers: Record<string, { package: string; settings: { baseURL: string } }>;
      };
      const [provider] = Object.values(config.providers);
      const key = readFileSync(join(scratch, "token.log"), "utf8").trim();
      const answer = await call(provider?.settings.baseURL ?? "", key);
      await runner.handlers["coding.stop"]({ job_id: JOB });
      return { status: answer.status, provider: provider?.package, calls };
    } finally {
      engine.close();
      engine.closeAllConnections();
    }
  };

  it.runIf(STANDS_IN_FOR_A_MAC).each([
    ["a path, read against the engine's address the app reaches", "/model-relay/dana/v1"],
    ["an address, used as it is", "ENGINE/model-relay/dana/v1"],
  ])(
    "sends its coding agent's model calls to the relay the engine named as %s",
    async (_, given) => {
      const relayed = await throughTheRelay(
        (engine) => ({
          base_url: given.replace("ENGINE", engine),
          token: "the-jobs-token",
          wire: "responses",
        }),
        (baseURL, key) =>
          fetch(`${baseURL}/responses`, {
            method: "POST",
            headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
            body: '{"input":"Fix it","stream":true}',
          }),
      );

      expect(relayed.status).toBe(200);
      expect(relayed.provider).toBe("aisdk:@ai-sdk/openai");
      expect(relayed.calls).toEqual([
        {
          path: "/model-relay/dana/v1/responses",
          key: "Bearer the-jobs-token",
          body: '{"input":"Fix it","stream":true}',
        },
      ]);
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "speaks the Messages API to the relay on the user's Anthropic or OpenRouter key, keyed as that API keys a call",
    async () => {
      const relayed = await throughTheRelay(
        () => ({ base_url: "/model-relay/dana/v1", token: "the-jobs-token", wire: "messages" }),
        (baseURL, key) =>
          fetch(`${baseURL}/messages`, {
            method: "POST",
            headers: { "x-api-key": key, "content-type": "application/json" },
            body: '{"messages":[],"stream":true}',
          }),
      );

      expect(relayed.status).toBe(200);
      expect(relayed.provider).toBe("aisdk:@ai-sdk/anthropic");
      // The forwarder's own key stays in the app: the engine gets the job's token alone.
      expect(relayed.calls).toEqual([
        {
          path: "/model-relay/dana/v1/messages",
          key: "Bearer the-jobs-token",
          body: '{"messages":[],"stream":true}',
        },
      ]);
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "is interrupted by a follow-up that takes the stopped turn's place",
    async () => {
      const { home, scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"]({ ...ATLAS, prompt: "Work SLOW" });
      await until(() => existsSync(join(scratch, "opencode.pid")));
      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Do this instead",
        mode: "interrupt",
      });
      await until(() => ended.length === 1);

      expect(ended[0]?.state).toBe("done");
      expect(ended[0]?.commits?.map((each) => each.subject)).toEqual(["Do this instead"]);
      expect(kinds(home).filter((kind) => kind === "idle")).toHaveLength(2);
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "is stopped with its server, its turn interrupted first so its messages are kept",
    async () => {
      const { home, scratch, runner, ended } = testComputer();

      await runner.handlers["coding.start"]({ ...ATLAS, prompt: "Work SLOW" });
      await until(() => existsSync(join(scratch, "opencode.pid")));
      const server = Number(readFileSync(join(scratch, "opencode.pid"), "utf8"));
      // Stopped once its first message shows in its Open view, as the user would see it: read live
      // through the app, so the app holds the turn it stops.
      await until(
        async () =>
          (await runner.handlers["coding.transcript"]({ job_id: JOB })).entries.length > 0,
      );

      const stopped = await runner.handlers["coding.stop"]({ job_id: JOB });

      expect(stopped.state).toBe("stopped");
      expect(await stillRunning(server)).toBe(false);
      expect(ended.map((each) => each.state)).toEqual(["stopped"]);
      expect(kinds(home)).toEqual(["user", "idle"]);
      expect(runner.busy()).toBe(false);
    },
  );

  it.runIf(STANDS_IN_FOR_A_MAC)(
    "deduplicates concurrent coding.start calls for the same job id",
    async () => {
      const { runner, ended, commands } = testComputer();

      const [first, second] = await Promise.all([
        runner.handlers["coding.start"]({ ...ATLAS, prompt: "Fix it" }),
        runner.handlers["coding.start"]({ ...ATLAS, prompt: "Fix it" }),
      ]);
      await until(() => ended.length >= 1 && !runner.busy());

      expect(first.job_id).toBe(JOB);
      expect(second.job_id).toBe(JOB);
      expect(ended).toHaveLength(1);
      expect(
        commands.filter((command) => command.startsWith("command -v") && command.includes("git")),
      ).toHaveLength(1);
    },
  );

  it("reads the binary path after any login-shell startup lines in foundBy", async () => {
    const run = async () => ({
      code: 0,
      output: "Welcome to zsh\nWarning: nvm not found\n/opt/homebrew/bin/git\n",
    });

    expect(await foundBy(run, "/Users/dana", "git")).toBe("/opt/homebrew/bin/git");
  });
});
