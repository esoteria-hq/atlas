// How each coding agent works on this Mac
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
import { execFileSync } from "node:child_process";
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { describe, expect, it, test } from "vitest";
import { isRecord, isString, isStringList, isStringOrNull } from "../../src/shared/narrow";
import { failure, lastWords, openCodeConfig, serve } from "../../src/main/coding-jobs/opencode";
import { piRelayModelsConfig } from "../../src/main/coding-jobs/pi-program";
import {
  claudeFlags,
  jsonLines,
  PROGRAMS,
  type SessionSpec,
} from "../../src/main/coding-jobs/programs";
import {
  MOST_ENTRIES,
  MOST_WORDS,
  newest,
  openCodeEntries,
} from "../../src/main/coding-jobs/transcript";
import { COMPUTER } from "./coding-jobs-mac";

const spec: SessionSpec = {
  binary: "/Users/dana/.local/bin/claude",
  repository: "/Users/dana/Atlas/coding-jobs/job-1/repo",
  output: "/Users/dana/Atlas/coding-jobs/job-1/events.jsonl",
  log: "/Users/dana/Atlas/coding-jobs/job-1/agent.log",
  session: "s-1",
  resume: true,
  brief: "Work only in this folder.",
  skills: "/Users/dana/Atlas/coding-jobs/job-1/coding-skills",
  model: null,
};

interface FlagExample {
  name: string;
  session: string;
  resume: boolean;
  brief: string;
  model: string | null;
  flags: string[];
}

function isFlagExample(value: unknown): value is FlagExample {
  return (
    isRecord(value) &&
    isString(value.name) &&
    isString(value.session) &&
    typeof value.resume === "boolean" &&
    isString(value.brief) &&
    isStringOrNull(value.model) &&
    isStringList(value.flags)
  );
}

function flagExamples(): FlagExample[] {
  const shared: unknown = JSON.parse(
    readFileSync(
      resolve(__dirname, "../../../cloud_computer/tests/claude_code_flags.json"),
      "utf8",
    ),
  );
  if (!isRecord(shared) || !Array.isArray(shared.examples) || !shared.examples.every(isFlagExample))
    throw new Error("claude_code_flags.json no longer holds examples of a session's flags");
  return shared.examples;
}

const DONE = [
  { id: "msg_1", type: "user", text: "Commit checked.txt." },
  {
    id: "msg_2",
    type: "assistant",
    agent: "atlas",
    finish: "tool-calls",
    content: [{ type: "tool", name: "shell", state: { status: "completed", input: {} } }],
  },
  {
    id: "msg_3",
    type: "assistant",
    agent: "atlas",
    finish: "stop",
    content: [{ type: "text", text: "I committed checked.txt on the Work branch." }],
  },
  { id: "msg_4", type: "idle", outcome: "succeeded" },
];
const UNREACHABLE = [
  { id: "msg_1", type: "user", text: "Commit checked.txt." },
  {
    id: "msg_2",
    type: "idle",
    outcome: "failed",
    error: { type: "provider.transport", message: "Cannot connect to API: ECONNREFUSED" },
  },
];

function globbed(pattern: string): RegExp {
  const parts = pattern.split("*").map((part) => part.replace(/[.+?^${}()|[\]\\]/g, "\\$&"));
  return new RegExp(`^${parts.join(".*")}$`);
}

function ranProcess(
  agent: "claude_code" | "codex",
  printed: object[] | null,
): Record<string, unknown>[] {
  const folder = mkdtempSync(join(tmpdir(), "atlas-coding-turn-"));
  const binary = join(folder, "agent");
  if (printed) {
    const lines = printed.map((line) => `echo '${JSON.stringify(line)}'`).join("\n");
    writeFileSync(binary, `#!/bin/sh\n${lines}\n`);
    chmodSync(binary, 0o755);
  }
  const process = PROGRAMS[agent].process({
    ...spec,
    binary,
    repository: folder,
    output: join(folder, "events.jsonl"),
    log: join(folder, "agent.log"),
    session: agent === "codex" ? null : "s-1",
    resume: false,
  });
  try {
    execFileSync("/bin/sh", ["-c", process.command], { env: { PATH: "/usr/bin:/bin" } });
  } catch {
    // How it ended is read from what it printed.
  }
  return jsonLines(readFileSync(join(folder, "events.jsonl"), "utf8"));
}

const BY_SIGN_IN = { type: "atlas", subtype: "signed_in", by: "sign_in" };
const BY_KEY = { type: "atlas", subtype: "signed_in", by: "key" };

function ranCodex(env: Record<string, string>): {
  said: Record<string, unknown>[];
  args: string;
  told: Record<string, unknown>[];
  written: string;
  keys: string;
} {
  const folder = mkdtempSync(join(tmpdir(), "atlas-coding-codex-"));
  const binary = join(folder, "codex");
  writeFileSync(
    binary,
    '#!/bin/sh\nif [ "$1 $2" = "login status" ]; then [ -n "$FAKE_SIGNED_IN" ]; exit $?; fi\n' +
      'echo "$*" > "$NOTES/args"\ncat > "$NOTES/told"\n' +
      'echo ${CODEX_API_KEY:+CODEX_API_KEY} ${OPENAI_API_KEY:+OPENAI_API_KEY} > "$NOTES/keys"\n',
  );
  chmodSync(binary, 0o755);
  const output = join(folder, "events.jsonl");
  const log = join(folder, "agent.log");
  const { command } = PROGRAMS.codex.process({
    ...spec,
    binary,
    repository: folder,
    output,
    log,
    session: null,
    resume: false,
  });
  execFileSync("/bin/sh", ["-c", command], {
    env: { PATH: "/usr/bin:/bin", NOTES: folder, ...env },
    input: "",
  });
  const read = (name: string) => readFileSync(join(folder, name), "utf8");
  return {
    said: jsonLines(read("events.jsonl")),
    args: read("args").trim(),
    told: jsonLines(read("told")),
    written: read("events.jsonl") + read("agent.log"),
    keys: read("keys").trim(),
  };
}

/** What Claude Code prints while Anthropic answers 401 to its key: it retries for minutes first. */
const CLAUDE_KEY_REFUSED = [
  { type: "system", subtype: "init", session_id: "s-1" },
  { type: "system", subtype: "api_retry", error_status: 401, session_id: "s-1" },
];
const THREAD_OPEN = { id: "thread", result: { thread: { id: "t-1" } } };
const CODEX_REFUSED = [
  THREAD_OPEN,
  {
    method: "error",
    params: { error: { message: "unexpected status 401 Unauthorized: Missing bearer" } },
  },
];

describe("Atlas's coding agent on this Mac", () => {
  const job = "/Users/dana/Atlas/coding-jobs/job-1";
  const relay = {
    base_url: "https://atlas.example.com/model-relay/dana/v1",
    token: "job-token",
    wire: "responses" as const,
  };
  const brief = "Commit to the Work branch.";
  const served = serve({
    binary:
      "/Users/dana/Library/Application Support/Atlas/coding-agent/opencode-2.2.7/package/bin/opencode",
    repository: `${job}/repo`,
    state: `${job}/opencode`,
    log: `${job}/agent.log`,
    port: 41234,
    relay,
    password: "server-password",
    brief,
    skills: `${job}/coding-skills`,
  });

  it("serves OpenCode on loopback for the job, its state in the job's folder and its secrets only in its environment", () => {
    expect(served.command).toContain("serve --hostname 127.0.0.1 --port 41234");
    expect(served.command).toContain(`XDG_DATA_HOME='${job}/opencode/data'`);
    expect(served.command).toContain(`npm_config_cache='${job}/opencode/npm'`);
    expect(served.env).toEqual({
      CODING_JOB_TOKEN: "job-token",
      OPENCODE_SERVER_PASSWORD: "server-password",
    });
    expect(served.command).not.toContain("job-token");
    expect(served.command).not.toContain("server-password");
  });

  it("runs the `atlas` agent with Atlas's brief as its whole prompt, the relay as its one provider and the coding skills", () => {
    const config = openCodeConfig(relay, brief, `${job}/coding-skills`);
    expect(served.command).toContain("OPENCODE_CONFIG_CONTENT=");
    expect(config).toMatchObject({
      default_agent: "atlas",
      agents: {
        atlas: {
          mode: "primary",
          system: "You are Atlas's coding agent.\n\nCommit to the Work branch.",
        },
        general: { system: expect.stringContaining("You are a helper of Atlas's coding agent") },
        explore: { system: expect.stringContaining("You are a helper of Atlas's coding agent") },
      },
      providers: {
        atlas: {
          package: "aisdk:@ai-sdk/openai",
          settings: {
            baseURL: "https://atlas.example.com/model-relay/dana/v1",
            apiKey: "{env:CODING_JOB_TOKEN}",
          },
        },
      },
      skills: [`${job}/coding-skills/skills`],
      update: "disable",
      share: "disabled",
    });
    expect(config["permissions"]).toEqual(
      expect.arrayContaining([{ action: "question", resource: "*", effect: "deny" }]),
    );
  });

  it("lets OpenCode read and list outside the repository, the job's box guarding it, but no .env file", () => {
    const rules = openCodeConfig(relay, brief, `${job}/coding-skills`)["permissions"];
    const effect = (action: string, resource: string) =>
      (Array.isArray(rules) ? rules : [])
        .filter(isRecord)
        .filter(
          (rule) =>
            (rule["action"] === "*" || rule["action"] === action) &&
            globbed(String(rule["resource"])).test(resource),
        )
        .at(-1)?.["effect"];

    expect(effect("external_directory", "/private/tmp/atlas-0123456789ab/notes.txt")).toBe("allow");
    expect(effect("read", "/private/tmp/atlas-0123456789ab/notes.txt")).toBe("allow");
    expect(effect("read", `${job}/repo/.env`)).toBe("deny");
    expect(effect("read", `${job}/repo/.env.local`)).toBe("deny");
    expect(effect("read", `${job}/repo/.env.example`)).toBe("allow");
  });

  it("turns off OpenCode's built-in skills that work outside the job, `report` among them", () => {
    const config = openCodeConfig(relay, brief, `${job}/coding-skills`);
    expect(config["policies"]).toEqual(
      ["report", "opencode", "browser"].map((skill) => ({
        action: "skill.use",
        resource: skill,
        effect: "deny",
      })),
    );
  });

  it("reads its last words as the summary, or why its turn failed", () => {
    expect(lastWords(DONE)).toBe("I committed checked.txt on the Work branch.");
    expect(failure(UNREACHABLE)).toContain("Cannot connect to API");
  });
});

describe("the user's own coding agents on this Mac", () => {
  it("runs Claude Code as one live session under the user's own settings, on the model named", () => {
    const { command: line } = PROGRAMS.claude_code.process({ ...spec, model: "claude-opus-5-5" });

    expect(line).toContain(
      "'-p' '--input-format' 'stream-json' '--output-format' 'stream-json' '--verbose'" +
        " '--replay-user-messages' '--dangerously-skip-permissions' '--resume' 's-1'",
    );
    expect(line).toContain("'--append-system-prompt' 'Work only in this folder.'");
    expect(line).toContain("'--model' 'claude-opus-5-5'");
    expect(line).not.toContain("<");
    expect(line).not.toContain("CLAUDE_CONFIG_DIR");
    expect(line).not.toContain("ANTHROPIC_API_KEY");
    expect(PROGRAMS.claude_code.process(spec).command).not.toContain("--model");
  });

  test.each(flagExamples())("gives Claude Code the cloud computer's flags: $name", (example) => {
    const { session, resume, brief, model } = example;

    expect(claudeFlags({ ...spec, session, resume, brief, model, skills: null })).toEqual(
      example.flags,
    );
    expect(claudeFlags({ ...spec, session, resume, brief, model }).slice(0, -2)).toEqual(
      example.flags,
    );
  });

  it("tells Claude Code a message with its images as image blocks, and interrupts its turn", () => {
    const shown = [{ path: "/r/uploads/shot.png", mediaType: "image/png", data: "iVBORw0K" }];

    const [told] = PROGRAMS.claude_code.tell([], 1, "Fix what it shows.", shown) ?? [];
    const [interrupt] = PROGRAMS.claude_code.interrupt([], 2);

    expect(told).toEqual({
      type: "user",
      message: {
        role: "user",
        content: [
          { type: "image", source: { type: "base64", media_type: "image/png", data: "iVBORw0K" } },
          { type: "text", text: "Fix what it shows." },
        ],
      },
      parent_tool_use_id: null,
    });
    expect(interrupt).toEqual({
      type: "control_request",
      request_id: "interrupt-2",
      request: { subtype: "interrupt" },
    });
  });

  it("sees Claude Code idle once it took every message and its turn's result came", () => {
    const echo = { type: "user", isReplay: true, message: { role: "user", content: "Fix it." } };
    const result = { type: "result", subtype: "success", is_error: false, result: "Fixed it." };
    const idle = PROGRAMS.claude_code.idle;

    expect(idle([], 0)).toBe(true);
    expect(idle([], 1)).toBe(false);
    expect(idle([echo], 1)).toBe(false);
    expect(idle([echo, result], 1)).toBe(true);
    expect(idle([echo, result, echo], 2)).toBe(false);
    expect(idle([echo, result, echo, result], 2)).toBe(true);
  });

  it("reads Claude Code's result, its interrupted turn and its sign-in missing", () => {
    const done = [
      { type: "system", subtype: "init", session_id: "s-1" },
      {
        type: "result",
        subtype: "success",
        is_error: false,
        result: "Fixed it.",
        session_id: "s-1",
      },
    ];
    const interrupted = [{ type: "result", subtype: "error_during_execution", is_error: true }];
    const signedOut = [
      { type: "result", is_error: true, result: "Not logged in · Please run /login" },
    ];

    expect(PROGRAMS.claude_code.outcome(done, false)).toMatchObject({
      state: "done",
      summary: "Fixed it.",
      session: "s-1",
    });
    expect(PROGRAMS.claude_code.outcome(interrupted, false)).toMatchObject({ state: "stopped" });
    expect(PROGRAMS.claude_code.outcome(signedOut, false)).toMatchObject({
      state: "failed",
      trouble: "not_signed_in",
    });
  });

  it("runs Codex's app server under the user's own sign-in, taking its thread up again", () => {
    const resumed = {
      ...spec,
      binary: "/opt/homebrew/bin/codex",
      session: "t-1",
      model: "gpt-5.5",
    };
    const { command: line } = PROGRAMS.codex.process(resumed);

    expect(line).toContain("app-server");
    expect(line).toContain("/opt/homebrew/bin/codex");
    expect(line).not.toContain("CODEX_HOME");
    expect(PROGRAMS.codex.opening(resumed, [])).toBeNull();
    expect(PROGRAMS.codex.opening(resumed, [BY_SIGN_IN])).toEqual([
      {
        id: "thread",
        method: "thread/resume",
        params: {
          cwd: spec.repository,
          approvalPolicy: "never",
          sandbox: "danger-full-access",
          developerInstructions: "Work only in this folder.",
          model: "gpt-5.5",
          threadId: "t-1",
        },
      },
    ]);
    const fresh = PROGRAMS.codex.opening({ ...spec, resume: false, session: null }, [BY_SIGN_IN]);
    expect(fresh?.at(-1)?.["method"]).toBe("thread/start");
  });

  it.skipIf(process.platform === "win32")(
    "starts Codex on the user's kept sign-in, else on the key in their environment in memory alone",
    () => {
      const key = "sk-proj-stand-in-0123456789";
      const kept = ranCodex({ CODEX_API_KEY: key, FAKE_SIGNED_IN: "1" });
      expect(kept.said).toEqual([BY_SIGN_IN]);
      expect(kept.args).toBe("app-server");
      expect(kept.told.map((line) => line["method"])).toEqual(["initialize", "initialized"]);

      for (const name of ["CODEX_API_KEY", "OPENAI_API_KEY"]) {
        const byKey = ranCodex({ [name]: key });
        expect(byKey.said, name).toEqual([BY_KEY]);
        expect(byKey.args).toBe('app-server -c cli_auth_credentials_store="ephemeral"');
        expect(byKey.told).toEqual([
          expect.objectContaining({ method: "initialize" }),
          { method: "initialized" },
          { id: "login", method: "account/login/start", params: { type: "apiKey", apiKey: key } },
        ]);
        expect(byKey.written).not.toContain(key);
      }
      const odd = ranCodex({ CODEX_API_KEY: 'sk-"odd\\key' });
      expect(odd.told.at(-1)?.["params"]).toEqual({ type: "apiKey", apiKey: 'sk-"odd\\key' });

      const none = ranCodex({});
      expect(none.said).toEqual([BY_SIGN_IN]);
      expect(none.told).toHaveLength(2);
    },
  );

  it.skipIf(process.platform === "win32")(
    "leaves CODEX_API_KEY out of Codex's environment, which Codex copies to disk, and keeps the user's OPENAI_API_KEY",
    () => {
      const key = "sk-proj-stand-in-0123456789";
      expect(ranCodex({ CODEX_API_KEY: key }).keys).toBe("");
      expect(ranCodex({ CODEX_API_KEY: key, FAKE_SIGNED_IN: "1" }).keys).toBe("");
      expect(ranCodex({ OPENAI_API_KEY: key }).keys).toBe("OPENAI_API_KEY");
    },
  );

  it("opens Codex's thread signed in by key only once that sign-in completed, and reads a refused key as the key's", () => {
    const completed = { method: "account/login/completed", params: { success: true, error: null } };
    const loginRefused = { id: "login", error: { code: -32600, message: "invalid API key" } };

    expect(PROGRAMS.codex.opening(spec, [BY_KEY])).toBeNull();
    expect(PROGRAMS.codex.opening(spec, [BY_KEY, completed])?.at(-1)?.["id"]).toBe("thread");
    expect(PROGRAMS.codex.refused([BY_KEY, loginRefused])).toBe("bad_key");
    expect(PROGRAMS.codex.outcome([BY_KEY, loginRefused], false)).toMatchObject({
      state: "failed",
      trouble: "bad_key",
      error: "Codex refused the OpenAI API key: invalid API key",
    });
    const refused = [BY_KEY, completed, ...CODEX_REFUSED];
    expect(PROGRAMS.codex.refused(refused)).toBe("bad_key");
    expect(PROGRAMS.codex.outcome(refused, true)).toMatchObject({
      state: "failed",
      trouble: "bad_key",
      error: expect.stringContaining("OpenAI refused the OpenAI API key"),
    });
  });

  it("tells Codex a turn with its images once its thread is open, and interrupts the running turn", () => {
    const shown = [{ path: "/r/uploads/shot.png", mediaType: "image/png", data: "iVBORw0K" }];
    const started = { method: "turn/started", params: { turn: { id: "turn-a" } } };
    const codex = PROGRAMS.codex;

    expect(codex.tell([], 1, "Fix it.", shown)).toBeNull();
    expect(codex.tell([THREAD_OPEN], 1, "Fix it.", shown)).toEqual([
      {
        id: "turn-1",
        method: "turn/start",
        params: {
          threadId: "t-1",
          input: [
            { type: "localImage", path: "/r/uploads/shot.png" },
            { type: "text", text: "Fix it.", text_elements: [] },
          ],
        },
      },
    ]);
    expect(codex.interrupt([THREAD_OPEN], 2)).toEqual([]);
    expect(codex.interrupt([THREAD_OPEN, started], 2)).toEqual([
      {
        id: "interrupt-2",
        method: "turn/interrupt",
        params: { threadId: "t-1", turnId: "turn-a" },
      },
    ]);
  });

  it("sees Codex idle once every turn it was told ended, and refuses what it asks", () => {
    const answered = { id: "turn-1", result: { turn: { id: "turn-a" } } };
    const started = { method: "turn/started", params: { turn: { id: "turn-a" } } };
    const completed = {
      method: "turn/completed",
      params: { turn: { id: "turn-a", status: "completed" } },
    };
    const asked = { id: 7, method: "item/tool/requestUserInput", params: {} };
    const codex = PROGRAMS.codex;

    expect(codex.idle([], 0)).toBe(false);
    expect(codex.idle([THREAD_OPEN], 0)).toBe(true);
    expect(codex.idle([THREAD_OPEN], 1)).toBe(false);
    expect(codex.idle([THREAD_OPEN, answered], 1)).toBe(false);
    expect(codex.idle([THREAD_OPEN, answered, started], 1)).toBe(false);
    expect(codex.idle([THREAD_OPEN, answered, started, completed], 1)).toBe(true);
    const [[id, answer] = ["", {}]] = codex.answers([THREAD_OPEN, asked], new Set());
    expect(id).toBe("7");
    expect(answer).toMatchObject({
      id: 7,
      error: { message: expect.stringContaining("without asking") },
    });
    expect(codex.answers([THREAD_OPEN, asked], new Set(["7"]))).toEqual([]);
  });

  it("reads Codex's last message as its summary, an interrupted turn and a refused sign-in", () => {
    const done = [
      THREAD_OPEN,
      {
        method: "item/completed",
        params: { item: { type: "agentMessage", text: "Fixed the footer." } },
      },
      { method: "turn/completed", params: { turn: { id: "turn-a", status: "completed" } } },
    ];
    const interrupted = [
      THREAD_OPEN,
      { method: "turn/completed", params: { turn: { id: "turn-a", status: "interrupted" } } },
    ];

    expect(PROGRAMS.codex.outcome(done, false)).toMatchObject({
      state: "done",
      summary: "Fixed the footer.",
      session: "t-1",
    });
    expect(PROGRAMS.codex.outcome(interrupted, false)).toMatchObject({ state: "stopped" });
    expect(PROGRAMS.codex.refused(CODEX_REFUSED)).toBe("not_signed_in");
    expect(PROGRAMS.codex.outcome(CODEX_REFUSED, true)).toMatchObject({
      state: "failed",
      trouble: "not_signed_in",
      error: expect.stringContaining("OpenAI refused Codex's sign-in"),
    });
  });

  it("reads Claude Code's key refused, while it still retries and in its result", () => {
    const refusedResult = [
      ...CLAUDE_KEY_REFUSED,
      { type: "result", is_error: true, api_error_status: 401, result: "Invalid API key" },
    ];

    expect(PROGRAMS.claude_code.refused(CLAUDE_KEY_REFUSED)).toBe("bad_key");
    expect(PROGRAMS.claude_code.refused(CLAUDE_KEY_REFUSED.slice(0, 1))).toBeNull();
    expect(PROGRAMS.claude_code.outcome(CLAUDE_KEY_REFUSED, true)).toMatchObject({
      state: "failed",
      trouble: "bad_key",
      error: "Anthropic refused the Claude API key.",
    });
    expect(PROGRAMS.claude_code.outcome(refusedResult, false)).toMatchObject({
      state: "failed",
      trouble: "bad_key",
      error: "Invalid API key",
    });
  });

  // The job's command line is a Mac's shell's, and Windows has no /bin/sh to run it.
  it.skipIf(process.platform === "win32")(
    "says the user's own coding agent isn't installed when its program is gone",
    () => {
      for (const agent of ["claude_code", "codex"] as const) {
        expect(PROGRAMS[agent].outcome(ranProcess(agent, null), false)).toMatchObject({
          state: "failed",
          trouble: "not_installed",
          error: `${PROGRAMS[agent].name} isn't installed on this ${COMPUTER}.`,
        });
      }
    },
  );
});

describe("a job's messages and steps for its Open view, as the cloud computer reads them", () => {
  it("reads OpenCode 2's messages: what it was asked, what it said, each tool it ran", () => {
    const tool = {
      type: "tool",
      name: "shell",
      state: { status: "error", input: { description: "Run the tests" }, content: [] },
    };
    const messages = [
      ...DONE.slice(0, 2),
      { id: "msg_5", type: "assistant", content: [{ type: "reasoning", text: "hmm" }, tool] },
      ...DONE.slice(2),
      ...UNREACHABLE,
    ];

    expect(openCodeEntries(messages)).toEqual([
      { role: "user", text: "Commit checked.txt.", tools: [] },
      { role: "assistant", text: "", tools: [{ tool: "shell", status: "completed", title: "" }] },
      {
        role: "assistant",
        text: "",
        tools: [{ tool: "shell", status: "error", title: "Run the tests" }],
      },
      { role: "assistant", text: "I committed checked.txt on the Work branch.", tools: [] },
      { role: "user", text: "Commit checked.txt.", tools: [] },
      { role: "assistant", text: "", tools: [] },
    ]);
  });

  it("reads Claude Code's events: each message it took, its words and its tools as they ended", () => {
    const said = [
      { type: "system", subtype: "init", session_id: "s-1" },
      {
        type: "user",
        isReplay: true,
        message: { role: "user", content: [{ type: "text", text: "Fix the login loop" }] },
      },
      {
        type: "assistant",
        message: {
          id: "m-1",
          content: [
            { type: "thinking", thinking: "Look first." },
            { type: "text", text: "Reading the handler." },
            { type: "tool_use", id: "t-1", name: "Read", input: { file_path: "src/login.py" } },
          ],
        },
      },
      {
        type: "assistant",
        message: {
          id: "m-1",
          content: [{ type: "tool_use", id: "t-2", name: "Bash", input: { command: "pytest" } }],
        },
      },
      {
        type: "user",
        message: {
          content: [
            { type: "tool_result", tool_use_id: "t-1", content: "redirect()" },
            { type: "tool_result", tool_use_id: "t-2", is_error: true, content: "1 failed" },
          ],
        },
      },
      { type: "assistant", message: { id: "m-2", model: "<synthetic>", content: [] } },
      {
        type: "assistant",
        message: { id: "m-3", content: [{ type: "text", text: "Fixed the redirect loop." }] },
      },
      { type: "result", subtype: "success", is_error: false, result: "Fixed the redirect loop." },
      { type: "user", isReplay: true, message: { role: "user", content: "Now the footer" } },
      { type: "result", subtype: "error_max_turns", is_error: true, result: "" },
    ];

    expect(PROGRAMS.claude_code.entries(said)).toEqual([
      { role: "user", text: "Fix the login loop", tools: [] },
      {
        role: "assistant",
        text: "Reading the handler.",
        tools: [
          { tool: "Read", status: "completed", title: "src/login.py", output: "redirect()" },
          { tool: "Bash", status: "error", title: "pytest", output: "1 failed" },
        ],
      },
      { role: "assistant", text: "Fixed the redirect loop.", tools: [] },
      { role: "user", text: "Now the footer", tools: [] },
      { role: "assistant", text: "", tools: [] },
    ]);
  });

  it("reads Codex's events: each message it took, and its commands and edits under its words", () => {
    const item = (each: object) => ({ method: "item/completed", params: { item: each } });
    const said = [
      { id: "thread", result: { thread: { id: "th_1" } } },
      item({ type: "userMessage", content: [{ type: "text", text: "Fix the login loop" }] }),
      item({ type: "reasoning", summary: ["Look first."] }),
      item({ type: "commandExecution", command: "pytest", exitCode: 1 }),
      item({ type: "fileChange", status: "completed", changes: [{ path: "src/login.py" }] }),
      item({ type: "mcpToolCall", server: "github", tool: "search", status: "completed" }),
      item({ type: "webSearch", query: "redirect loop" }),
      item({ type: "agentMessage", text: "Fixed the redirect loop." }),
      { method: "turn/completed", params: { turn: { id: "turn_1", status: "completed" } } },
      item({ type: "userMessage", content: [{ type: "text", text: "Now the footer" }] }),
      {
        method: "turn/completed",
        params: { turn: { id: "turn_2", status: "failed", error: { message: "Usage limit" } } },
      },
    ];

    expect(PROGRAMS.codex.entries(said)).toEqual([
      { role: "user", text: "Fix the login loop", tools: [] },
      {
        role: "assistant",
        text: "Fixed the redirect loop.",
        tools: [
          { tool: "exec_command", status: "error", title: "pytest" },
          { tool: "apply_patch", status: "completed", title: "src/login.py" },
          { tool: "github.search", status: "completed", title: "github.search" },
          { tool: "web_search", status: "completed", title: "redirect loop" },
        ],
      },
      { role: "user", text: "Now the footer", tools: [] },
      { role: "assistant", text: "", tools: [] },
    ]);
  });

  it("keeps the newest 400 entries and says older ones were left out, each message's words cut", () => {
    const many = Array.from({ length: 401 }, (_, at) => ({
      type: "user",
      text: at === 400 ? "x".repeat(MOST_WORDS + 5) : `ask ${at}`,
    }));

    const { entries, cut } = newest(openCodeEntries(many));

    expect(cut).toBe(true);
    expect(entries).toHaveLength(MOST_ENTRIES);
    expect(entries[0]?.text).toBe("ask 1");
    expect(entries.at(-1)?.text).toHaveLength(MOST_WORDS);
    expect(newest(openCodeEntries(many.slice(0, 2)))).toEqual({
      entries: [
        { role: "user", text: "ask 0", tools: [] },
        { role: "user", text: "ask 1", tools: [] },
      ],
      cut: false,
    });
  });
});

describe("ACP and Pi protocol enhancements for Coding Phase 1", () => {
  const sessionReady = [
    { jsonrpc: "2.0", id: "init-1", result: { protocolVersion: 1 } },
    { jsonrpc: "2.0", id: "sess-1", result: { sessionId: "acp-s-1" } },
  ];

  it("prepends ACP session/set_model on the first turn when model is set and ignores -32601 errors on model-1", () => {
    const firstWithModel = PROGRAMS.acp.tell(sessionReady, 1, "Fix tests.", [], "claude-sonnet-4");
    expect(firstWithModel).toEqual([
      {
        jsonrpc: "2.0",
        id: "model-1",
        method: "session/set_model",
        params: { sessionId: "acp-s-1", modelId: "claude-sonnet-4" },
      },
      {
        jsonrpc: "2.0",
        id: "turn-1",
        method: "session/prompt",
        params: { sessionId: "acp-s-1", prompt: [{ type: "text", text: "Fix tests." }] },
      },
    ]);

    const secondWithModel = PROGRAMS.acp.tell(sessionReady, 2, "Follow up.", [], "claude-sonnet-4");
    expect(secondWithModel).toHaveLength(1);
    expect(secondWithModel?.[0]?.["method"]).toBe("session/prompt");

    const firstNoModel = PROGRAMS.acp.tell(sessionReady, 1, "Fix tests.", [], null);
    expect(firstNoModel).toHaveLength(1);
    expect(firstNoModel?.[0]?.["method"]).toBe("session/prompt");

    const withModelError = [
      ...sessionReady,
      { jsonrpc: "2.0", id: "model-1", error: { code: -32601, message: "Method not found" } },
      {
        jsonrpc: "2.0",
        id: "model-1",
        error: { code: -32000, message: "Auth required on unsupported method" },
      },
      {
        jsonrpc: "2.0",
        method: "session/update",
        params: {
          sessionId: "acp-s-1",
          update: {
            sessionUpdate: "agent_message_chunk",
            content: { type: "text", text: "Done anyway." },
          },
        },
      },
      { jsonrpc: "2.0", id: "turn-1", result: { stopReason: "end_turn" } },
    ];
    expect(PROGRAMS.acp.refused(withModelError)).toBeNull();
    expect(PROGRAMS.acp.outcome(withModelError, false)).toEqual({
      state: "done",
      error: null,
      trouble: null,
      session: "acp-s-1",
      summary: "Done anyway.",
    });
  });

  it("preserves tool outputs from rawOutput, output, and content blocks in ACP entries", () => {
    const said = [
      ...sessionReady,
      {
        jsonrpc: "2.0",
        method: "session/update",
        params: {
          sessionId: "acp-s-1",
          update: {
            sessionUpdate: "tool_call",
            toolCallId: "tc-1",
            title: "Run tests",
            status: "running",
            rawInput: { command: "bun test" },
          },
        },
      },
      {
        jsonrpc: "2.0",
        method: "session/update",
        params: {
          sessionId: "acp-s-1",
          update: {
            sessionUpdate: "tool_call_update",
            toolCallId: "tc-1",
            status: "completed",
            rawOutput: "3 passed",
          },
        },
      },
      {
        jsonrpc: "2.0",
        method: "session/update",
        params: {
          sessionId: "acp-s-1",
          update: {
            sessionUpdate: "tool_call",
            toolCallId: "tc-2",
            title: "Read file",
            status: "completed",
            rawInput: { path: "src/app.ts" },
            content: [
              { type: "content", content: { type: "text", text: "line 1" } },
              { type: "text", text: "line 2" },
            ],
          },
        },
      },
      {
        jsonrpc: "2.0",
        method: "session/update",
        params: {
          sessionId: "acp-s-1",
          update: {
            sessionUpdate: "tool_call",
            toolCallId: "tc-3",
            title: "Inspect",
            status: "running",
            rawInput: { query: "status" },
          },
        },
      },
      {
        jsonrpc: "2.0",
        method: "session/update",
        params: {
          sessionId: "acp-s-1",
          update: {
            sessionUpdate: "tool_call_update",
            toolCallId: "tc-3",
            status: "completed",
            output: { ok: true, count: 2 },
          },
        },
      },
      { jsonrpc: "2.0", id: "turn-1", result: { stopReason: "end_turn" } },
    ];

    expect(PROGRAMS.acp.entries(said)).toEqual([
      {
        role: "assistant",
        text: "",
        tools: [
          { tool: "Run tests", status: "completed", title: "bun test", output: "3 passed" },
          { tool: "Read file", status: "completed", title: "src/app.ts", output: "line 1\nline 2" },
          {
            tool: "Inspect",
            status: "completed",
            title: "status",
            output: '{"ok":true,"count":2}',
          },
        ],
      },
    ]);
  });

  it("writes Pi relay models.json on responses and messages wires and respects explicit model override", () => {
    const jobRoot = mkdtempSync(join(tmpdir(), "atlas-pi-relay-"));
    try {
      const repo = join(jobRoot, "repo");
      const baseSpec: SessionSpec = {
        ...spec,
        binary: "/usr/local/bin/pi",
        repository: repo,
        session: "sess-pi-1",
        resume: false,
        skills: join(jobRoot, "coding-skills"),
        model: null,
      };

      const responsesTurn = PROGRAMS.pi.process({
        ...baseSpec,
        relay: {
          base_url: "http://127.0.0.1:43210/v1",
          token: "loopback-secret-1",
          wire: "responses",
        },
      });
      const relayDir = join(jobRoot, "state", "pi-relay");
      const modelsPath = join(relayDir, "models.json");
      expect(existsSync(modelsPath)).toBe(true);
      expect(JSON.parse(readFileSync(modelsPath, "utf8"))).toEqual({
        providers: {
          atlas: {
            baseUrl: "http://127.0.0.1:43210/v1",
            api: "openai-responses",
            apiKey: "CODING_JOB_TOKEN",
            models: [
              {
                id: "coding",
                name: "Atlas's model",
                reasoning: true,
                input: ["text", "image"],
                contextWindow: 128_000,
                maxTokens: 32_000,
              },
            ],
          },
        },
      });
      expect(responsesTurn.command).toContain("'--provider' 'atlas' '--model' 'coding'");
      expect(responsesTurn.command).toContain("'--offline'");
      expect(responsesTurn.command).toContain(
        `'--skill' '${join(jobRoot, "coding-skills", "skills")}'`,
      );
      expect(responsesTurn.command).not.toContain("loopback-secret-1");
      expect(responsesTurn.env).toEqual({
        PI_CODING_AGENT_DIR: relayDir,
        CODING_JOB_TOKEN: "loopback-secret-1",
        PI_OFFLINE: "1",
        PI_TELEMETRY: "0",
      });

      const messagesConfig = piRelayModelsConfig({
        base_url: "https://atlas.example.com/model-relay/dana/v1",
        token: "loopback-secret-2",
        wire: "messages",
      });
      expect(messagesConfig).toMatchObject({
        providers: {
          atlas: {
            baseUrl: "https://atlas.example.com/model-relay/dana",
            api: "anthropic-messages",
            apiKey: "CODING_JOB_TOKEN",
          },
        },
      });

      const explicitModelTurn = PROGRAMS.pi.process({
        ...baseSpec,
        model: "anthropic/claude-sonnet-4",
        relay: {
          base_url: "http://127.0.0.1:43210",
          token: "loopback-secret-3",
          wire: "messages",
        },
      });
      expect(explicitModelTurn.command).toContain("'--model' 'anthropic/claude-sonnet-4'");
      expect(explicitModelTurn.command).toContain("'--offline'");
      expect(explicitModelTurn.command).not.toContain("'--provider' 'atlas'");
      expect(explicitModelTurn.env).toEqual({ PI_TELEMETRY: "0" });

      const unRelayedTurn = PROGRAMS.pi.process({ ...baseSpec, relay: null });
      expect(unRelayedTurn.command).toContain("'--offline'");
      expect(unRelayedTurn.command).not.toContain("'--provider' 'atlas'");
      expect(unRelayedTurn.env).toEqual({ PI_TELEMETRY: "0" });
    } finally {
      rmSync(jobRoot, { recursive: true, force: true });
    }
  });

  it("preserves tool output in Pi entries when tool_execution_end carries result", () => {
    const said = [
      { type: "tool_execution_start", toolName: "bash", args: { command: "echo hi" } },
      {
        type: "tool_execution_end",
        toolName: "bash",
        isError: false,
        result: { content: [{ type: "text", text: "hi\n" }] },
      },
      { type: "tool_execution_start", toolName: "read", args: { path: "a.txt" } },
      { type: "tool_execution_end", toolName: "read", isError: true, result: "ENOENT: a.txt" },
      {
        type: "message_end",
        message: { role: "assistant", content: [{ type: "text", text: "Checked." }] },
      },
    ];

    expect(PROGRAMS.pi.entries(said)).toEqual([
      {
        role: "assistant",
        text: "Checked.",
        tools: [
          { tool: "bash", status: "completed", title: "echo hi", output: "hi" },
          { tool: "read", status: "error", title: "a.txt", output: "ENOENT: a.txt" },
        ],
      },
    ]);
  });
});
