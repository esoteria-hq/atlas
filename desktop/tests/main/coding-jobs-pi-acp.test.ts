// ACP session/set_model, ACP tool output capture, and Pi relay models.json unit tests.
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { piRelayModelsConfig } from "../../src/main/coding-jobs/pi-program";
import { PROGRAMS, type SessionSpec } from "../../src/main/coding-jobs/programs";
import { NotHanded } from "../../src/main/coding-jobs/uploads";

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

  it.skipIf(process.platform === "win32")(
    "refuses symlinked pi-relay dir or models.json while still allowing normal multi-turn overwrites",
    () => {
      const root = mkdtempSync(join(tmpdir(), "atlas-pi-relay-symlink-"));
      try {
        const outside = join(root, "outside");
        mkdirSync(outside, { recursive: true });
        const relay = {
          base_url: "http://127.0.0.1:43210/v1",
          token: "loopback-secret-1",
          wire: "responses" as const,
        };

        const jobDirLink = join(root, "job-dir-link");
        mkdirSync(join(jobDirLink, "state"), { recursive: true });
        symlinkSync(outside, join(jobDirLink, "state", "pi-relay"));
        expect(() =>
          PROGRAMS.pi.process({
            ...spec,
            binary: "/usr/local/bin/pi",
            repository: join(jobDirLink, "repo"),
            model: null,
            relay,
          }),
        ).toThrow(NotHanded);
        expect(existsSync(join(outside, "models.json"))).toBe(false);

        const jobFileLink = join(root, "job-file-link");
        const outsideTarget = join(outside, "victim.json");
        writeFileSync(outsideTarget, "original-content", "utf8");
        mkdirSync(join(jobFileLink, "state", "pi-relay"), { recursive: true });
        symlinkSync(outsideTarget, join(jobFileLink, "state", "pi-relay", "models.json"));
        expect(() =>
          PROGRAMS.pi.process({
            ...spec,
            binary: "/usr/local/bin/pi",
            repository: join(jobFileLink, "repo"),
            model: null,
            relay,
          }),
        ).toThrow(NotHanded);
        expect(readFileSync(outsideTarget, "utf8")).toBe("original-content");

        const jobNormal = join(root, "job-normal");
        mkdirSync(jobNormal, { recursive: true });
        PROGRAMS.pi.process({
          ...spec,
          binary: "/usr/local/bin/pi",
          repository: join(jobNormal, "repo"),
          model: null,
          relay,
        });
        PROGRAMS.pi.process({
          ...spec,
          binary: "/usr/local/bin/pi",
          repository: join(jobNormal, "repo"),
          model: null,
          relay: {
            base_url: "http://127.0.0.1:43211/v1",
            token: "loopback-secret-2",
            wire: "responses",
          },
        });
        const modelsPath = join(jobNormal, "state", "pi-relay", "models.json");
        expect(JSON.parse(readFileSync(modelsPath, "utf8"))).toMatchObject({
          providers: { atlas: { baseUrl: "http://127.0.0.1:43211/v1" } },
        });
      } finally {
        rmSync(root, { recursive: true, force: true });
      }
    },
  );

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

  it("correlates out-of-order Pi tool completions by toolCallId and falls back past empty ACP text fields", () => {
    const piSaid = [
      {
        type: "tool_execution_start",
        toolCallId: "c1",
        toolName: "bash",
        args: { command: "first" },
      },
      {
        type: "tool_execution_start",
        toolCallId: "c2",
        toolName: "bash",
        args: { command: "second" },
      },
      {
        type: "tool_execution_end",
        toolCallId: "c2",
        toolName: "bash",
        isError: false,
        result: { content: [{ type: "text", text: "out-2" }] },
      },
      {
        type: "tool_execution_end",
        toolCallId: "c1",
        toolName: "bash",
        isError: false,
        result: { content: [{ type: "text", text: "out-1" }] },
      },
      {
        type: "message_end",
        message: { role: "assistant", content: [{ type: "text", text: "Both finished." }] },
      },
    ];
    expect(PROGRAMS.pi.entries(piSaid)).toEqual([
      {
        role: "assistant",
        text: "Both finished.",
        tools: [
          { tool: "bash", status: "completed", title: "first", output: "out-1" },
          { tool: "bash", status: "completed", title: "second", output: "out-2" },
        ],
      },
    ]);

    const acpSaid = [
      ...sessionReady,
      {
        jsonrpc: "2.0",
        method: "session/update",
        params: {
          sessionId: "acp-s-1",
          update: {
            sessionUpdate: "tool_call",
            toolCallId: "tc-empty-text",
            title: "Read",
            status: "completed",
            rawInput: { path: "f.ts" },
            text: "",
            content: [
              { type: "content", text: "", content: { type: "text", text: "nested body" } },
            ],
          },
        },
      },
      { jsonrpc: "2.0", id: "turn-1", result: { stopReason: "end_turn" } },
    ];
    expect(PROGRAMS.acp.entries(acpSaid)).toEqual([
      {
        role: "assistant",
        text: "",
        tools: [{ tool: "Read", status: "completed", title: "f.ts", output: "nested body" }],
      },
    ]);
  });
});
