// Direct coding runtime tests: live progress push, Plan/Build/Auto modes & ACP permission
// passthrough, and Atlas Context MCP loopback bridge & harness injection.
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { CodingJobOnTheMac, CodingProgressOnTheMac } from "../../src/contract/generated";
import {
  acpProgram,
  pendingPermissionOf,
  permissionReplyLine,
} from "../../src/main/coding-jobs/acp-program";
import { localCodingJobs, type LocalCodingJobs } from "../../src/main/coding-jobs/jobs";
import { forwardMcp, mcpAddress } from "../../src/main/coding-jobs/mcp-bridge";
import { forwardRelay } from "../../src/main/coding-jobs/relay";
import { openCodeConfig, serve } from "../../src/main/coding-jobs/opencode";
import { PROGRAMS, type SessionSpec } from "../../src/main/coding-jobs/programs";
import { decorateFirstPrompt, keptFrom } from "../../src/main/coding-jobs/turn";
import { type LineSocket, openDeviceLine } from "../../src/main/device/line";

const cleanups: (() => void)[] = [];
const activeRunners: LocalCodingJobs[] = [];

afterEach(() => {
  for (const runner of activeRunners.splice(0)) runner.stopAll();
  for (const fn of cleanups.splice(0).reverse()) {
    try {
      fn();
    } catch {
      // Ignore temp cleanup errors.
    }
  }
});

function makeTempDir(prefix: string): string {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  cleanups.push(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

async function waitFor(check: () => boolean, timeoutMs = 15_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (!check()) {
    if (Date.now() > deadline) throw new Error("Timed out waiting for condition.");
    await new Promise((resolve) => setTimeout(resolve, 40));
  }
}

describe("Device WS coding_job_progress and Kept persistence", () => {
  it("sends coding_job_progress frames over DeviceLine", () => {
    const sent: unknown[] = [];
    let socketEvents!: { open(): void; message(text: string): void; closed(): void };
    const line = openDeviceLine({
      connection: () => ({ serverUrl: "https://atlas.example.com", token: "tok" }),
      open: (_url, _protocols, events): LineSocket => {
        socketEvents = events;
        return {
          send: (text) => sent.push(JSON.parse(text)),
          close: () => undefined,
        };
      },
      hello: () => ({
        device_id: "dev-1",
        name: "Dev Machine",
        platform: "linux",
        connectors: ["mac_commands"],
      }),
      answer: async () => ({ files: [] }),
    });
    cleanups.push(() => line.stop());
    socketEvents.open();

    const progress: CodingProgressOnTheMac = {
      job_id: "job-0123456789abcdef",
      entries: [{ role: "assistant", text: "Checking tests...", tools: [] }],
      cut: false,
      changes: { added: 3, removed: 1, files: 1 },
      pending_permission: {
        request_id: "perm-1",
        tool: "execute",
        title: "Run tests",
        command: "bun test",
        options: [{ id: "allow-once", label: "Allow once", kind: "allow_once" }],
      },
    };
    line.codingJobProgress(progress);

    expect(sent.at(-1)).toEqual({ type: "coding_job_progress", progress });
  });

  it("reads legacy job.json without new fields and decorates first prompt for Plan mode and pinned skills", () => {
    const legacy = keptFrom(
      JSON.stringify({
        job_id: "job-0123456789abcdef",
        agent: "acp",
        repo: null,
        work_branch: "atlas/job-1",
        title: "Legacy job",
        draft: false,
        brief: "",
        relay_url: null,
        session: null,
        start: null,
        turns: 1,
        pr_url: null,
        end: null,
        told: false,
      }),
    );
    expect(legacy).not.toBeNull();
    expect(legacy?.mode).toBe("auto");
    expect(legacy?.workspace_mode).toBe("worktree");
    expect(legacy?.skills).toEqual([]);
    expect(legacy?.mcp_url).toBeNull();

    expect(decorateFirstPrompt("Fix bug", "auto", [])).toBe("Fix bug");
    const planWithSkills = decorateFirstPrompt("Refactor auth", "plan", ["security", "tdd"]);
    expect(planWithSkills).toContain("Plan (read-only)");
    expect(planWithSkills).toContain("security, tdd");
    expect(planWithSkills).toContain("Refactor auth");
  });
});

describe("ACP interactive Build/Plan permission passthrough", () => {
  const permEvent = {
    jsonrpc: "2.0",
    id: "perm-42",
    method: "session/request_permission",
    params: {
      sessionId: "acp-s-1",
      toolCall: {
        toolCallId: "tc-1",
        kind: "execute",
        title: "Run migration",
        rawInput: { command: "bun run migrate" },
      },
      options: [
        { optionId: "opt-once", name: "Allow once", kind: "allow_once" },
        { optionId: "opt-always", name: "Always allow", kind: "allow_always" },
      ],
    },
  };

  const readPermEvent = {
    jsonrpc: "2.0",
    id: "perm-read",
    method: "session/request_permission",
    params: {
      sessionId: "acp-s-1",
      toolCall: {
        toolCallId: "tc-2",
        kind: "read",
        title: "Read package.json",
        rawInput: { path: "package.json" },
      },
      options: [{ optionId: "opt-read", name: "Allow", kind: "allow_once" }],
    },
  };

  it("handles Build, Plan, and Auto permission policies and builds JSON-RPC replies", () => {
    expect(acpProgram.answers([permEvent], new Set(), "build")).toEqual([]);
    const pending = pendingPermissionOf([permEvent], new Set());
    expect(pending).toEqual({
      request_id: "perm-42",
      tool: "execute",
      title: "Run migration",
      command: "bun run migrate",
      options: [
        { id: "opt-once", label: "Allow once", kind: "allow_once" },
        { id: "opt-always", label: "Always allow", kind: "allow_always" },
      ],
    });
    expect(pendingPermissionOf([permEvent], new Set(["perm-42"]))).toBeNull();

    expect(permissionReplyLine("perm-42", "allow_once", "opt-once")).toEqual({
      jsonrpc: "2.0",
      id: "perm-42",
      result: { outcome: { outcome: "selected", optionId: "opt-once" } },
    });
    expect(permissionReplyLine("perm-42", "deny")).toEqual({
      jsonrpc: "2.0",
      id: "perm-42",
      result: { outcome: { outcome: "cancelled" } },
    });

    const planMutating = acpProgram.answers([permEvent], new Set(), "plan");
    expect(planMutating).toEqual([
      [
        "perm-42",
        {
          jsonrpc: "2.0",
          id: "perm-42",
          result: { outcome: { outcome: "cancelled" } },
        },
      ],
    ]);

    const planReadOnly = acpProgram.answers([readPermEvent], new Set(), "plan");
    expect(planReadOnly).toEqual([
      [
        "perm-read",
        {
          jsonrpc: "2.0",
          id: "perm-read",
          result: { outcome: { outcome: "selected", optionId: "opt-read" } },
        },
      ],
    ]);

    const autoMutating = acpProgram.answers([permEvent], new Set(), "auto");
    expect(autoMutating[0]?.[1]).toEqual({
      jsonrpc: "2.0",
      id: "perm-42",
      result: { outcome: { outcome: "selected", optionId: "opt-once" } },
    });
  });

  it.runIf(process.platform !== "win32")(
    "streams live progress, surfaces Build permission prompts, accepts coding.permission_reply, and cancels mutating tools in Plan mode",
    async () => {
      const root = makeTempDir("atlas-acp-perm-");
      const home = join(root, "home");
      const binDir = join(root, "bin");
      mkdirSync(home, { recursive: true });
      mkdirSync(binDir, { recursive: true });
      const harnessPath = join(binDir, "fake-acp");
      writeFileSync(
        harnessPath,
        `#!/usr/bin/env python3
import json, sys
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

session_id = "acp-sess-1"
pending_turn = None
seen_prompt = ""
seen_mcp = []

for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    method = msg.get("method")
    if method == "initialize":
        emit({"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": 1}})
    elif method == "session/new":
        seen_mcp = msg.get("params", {}).get("mcpServers", [])
        Path("mcp-seen.json").write_text(json.dumps(seen_mcp))
        emit({"jsonrpc": "2.0", "id": msg["id"], "result": {"sessionId": session_id}})
    elif method == "session/prompt":
        pending_turn = msg["id"]
        parts = msg.get("params", {}).get("prompt", [])
        seen_prompt = "\\n".join(p.get("text", "") for p in parts if p.get("type") == "text")
        Path("prompt-seen.txt").write_text(seen_prompt)
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "Requesting permission..."},
                },
            },
        })
        emit({
            "jsonrpc": "2.0",
            "id": "perm-run-1",
            "method": "session/request_permission",
            "params": {
                "sessionId": session_id,
                "toolCall": {
                    "toolCallId": "tc-1",
                    "kind": "execute",
                    "title": "Run shell command",
                    "rawInput": {"command": "echo hi > built.txt"},
                },
                "options": [
                    {"optionId": "allow-once", "name": "Allow once", "kind": "allow_once"},
                    {"optionId": "allow-always", "name": "Always allow", "kind": "allow_always"},
                ],
            },
        })
    elif "result" in msg and msg.get("id") == "perm-run-1":
        outcome = msg["result"].get("outcome", {})
        Path("perm-reply.json").write_text(json.dumps(outcome))
        if outcome.get("outcome") == "selected":
            Path("built.txt").write_text("allowed\\n")
            text = "Permission granted and applied."
        else:
            text = "Permission cancelled; plan only."
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": " " + text},
                },
            },
        })
        emit({"jsonrpc": "2.0", "id": pending_turn, "result": {"stopReason": "end_turn"}})
`,
      );
      chmodSync(harnessPath, 0o755);

      const ended: CodingJobOnTheMac[] = [];
      const progressEvents: CodingProgressOnTheMac[] = [];
      const jobs = localCodingJobs({
        home,
        shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
        env: { ...process.env, HOME: home, PATH: `${binDir}:/usr/bin:/bin` },
        openCode: async () => "/nonexistent/opencode",
        offLimits: () => false,
        paths: { temps: root },
        ended: (job) => ended.push(job),
        progress: (p) => progressEvents.push(p),
      });
      activeRunners.push(jobs);

      const buildJobId = "job-1111111111111111";
      await jobs.handlers["coding.start"]({
        job_id: buildJobId,
        agent: "acp",
        repo: null,
        work_branch: `atlas/${buildJobId}`,
        title: "Build interactive job",
        prompt: "Create built.txt",
        brief: "",
        mode: "build",
        harness: { id: "fake-acp", name: "Fake ACP", command: harnessPath },
      });

      await waitFor(() =>
        progressEvents.some(
          (p) => p.job_id === buildJobId && p.pending_permission?.request_id === "perm-run-1",
        ),
      );
      const asked = progressEvents.find(
        (p) => p.job_id === buildJobId && p.pending_permission?.request_id === "perm-run-1",
      );
      expect(asked?.pending_permission).toMatchObject({
        request_id: "perm-run-1",
        tool: "execute",
        title: "Run shell command",
        command: "echo hi > built.txt",
      });
      expect(ended.find((j) => j.job_id === buildJobId)).toBeUndefined();

      const replied = await jobs.handlers["coding.permission_reply"]({
        job_id: buildJobId,
        request_id: "perm-run-1",
        decision: "allow_once",
        option_id: "allow-once",
      });
      expect(replied).toEqual({ job_id: buildJobId, accepted: true });

      await waitFor(() => ended.some((j) => j.job_id === buildJobId));
      const buildEnd = ended.find((j) => j.job_id === buildJobId);
      expect(buildEnd?.state).toBe("done");
      expect(buildEnd?.summary).toContain("Permission granted and applied.");
      expect(
        readFileSync(join(home, "Atlas/coding-jobs", buildJobId, "repo", "built.txt"), "utf8"),
      ).toBe("allowed\n");

      const planJobId = "job-2222222222222222";
      await jobs.handlers["coding.start"]({
        job_id: planJobId,
        agent: "acp",
        repo: null,
        work_branch: `atlas/${planJobId}`,
        title: "Plan job",
        prompt: "Plan the refactor",
        brief: "",
        mode: "plan",
        skills: ["architect", "tdd"],
        harness: { id: "fake-acp", name: "Fake ACP", command: harnessPath },
      });
      await waitFor(() => ended.some((j) => j.job_id === planJobId));
      const planEnd = ended.find((j) => j.job_id === planJobId);
      expect(planEnd?.state).toBe("done");
      expect(planEnd?.summary).toContain("Permission cancelled");
      const planPrompt = readFileSync(
        join(home, "Atlas/coding-jobs", planJobId, "repo", "prompt-seen.txt"),
        "utf8",
      );
      expect(planPrompt).toContain("Plan (read-only)");
      expect(planPrompt).toContain("architect, tdd");
      expect(existsSync(join(home, "Atlas/coding-jobs", planJobId, "repo", "built.txt"))).toBe(
        false,
      );
    },
  );
});

describe("Atlas Context MCP loopback bridge and harness injection", () => {
  it("forwards authenticated MCP calls without exposing the engine token, and resolves relative MCP paths", async () => {
    expect(mcpAddress("/mcp/coding/job-1", "http://127.0.0.1:8000/")).toBe(
      "http://127.0.0.1:8000/mcp/coding/job-1",
    );
    expect(mcpAddress("https://atlas.example.com/mcp/1", null)).toBe(
      "https://atlas.example.com/mcp/1",
    );

    const seen: { url: string; auth: string; body: string }[] = [];
    const upstream = createServer((req, res) => {
      const chunks: Buffer[] = [];
      req.on("data", (c: Buffer) => chunks.push(c));
      req.on("end", () => {
        seen.push({
          url: req.url ?? "",
          auth: req.headers.authorization ?? "",
          body: Buffer.concat(chunks).toString("utf8"),
        });
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { tools: [] } }));
      });
    });
    await new Promise<void>((resolve) => upstream.listen(0, "127.0.0.1", resolve));
    cleanups.push(() => upstream.close());
    const addr = upstream.address();
    const port = typeof addr === "object" && addr ? addr.port : 0;

    const bridge = await forwardMcp(() => ({
      url: `http://127.0.0.1:${port}/mcp/coding/job-1`,
      token: "real-engine-mcp-secret",
    }));
    cleanups.push(() => void bridge.close());

    expect(bridge.mcp.url).toMatch(/^http:\/\/127\.0\.0\.1:\d+\/mcp$/);
    expect(bridge.mcp.token).not.toBe("real-engine-mcp-secret");

    const unauth = await fetch(bridge.mcp.url, { method: "POST", body: "{}" });
    expect(unauth.status).toBe(401);

    const ok = await fetch(`${bridge.mcp.url}?session=s1`, {
      method: "POST",
      headers: {
        authorization: `Bearer ${bridge.mcp.token}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
    });
    expect(ok.status).toBe(200);
    expect(await ok.json()).toEqual({ jsonrpc: "2.0", id: 1, result: { tools: [] } });
    expect(seen).toEqual([
      {
        url: "/mcp/coding/job-1?session=s1",
        auth: "Bearer real-engine-mcp-secret",
        body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
      },
    ]);
  });

  it("strips Electron net.fetch forbidden request headers in both model relay and MCP bridge", async () => {
    const forwardedHeaders: Record<string, string | string[] | undefined>[] = [];
    const upstream = createServer((req, res) => {
      forwardedHeaders.push({ ...req.headers });
      req.resume();
      req.on("end", () => {
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ ok: true }));
      });
    });
    await new Promise<void>((resolve) => upstream.listen(0, "127.0.0.1", resolve));
    cleanups.push(() => upstream.close());
    const addr = upstream.address();
    const port = typeof addr === "object" && addr ? addr.port : 0;

    const relay = await forwardRelay(() => ({
      base_url: `http://127.0.0.1:${port}/model-relay/prof/v1`,
      token: "real-relay-secret",
      wire: "responses",
    }));
    cleanups.push(() => void relay.close());

    const bridge = await forwardMcp(() => ({
      url: `http://127.0.0.1:${port}/coding-mcp/prof/mcp`,
      token: "real-mcp-secret",
    }));
    cleanups.push(() => void bridge.close());

    const forbidden = {
      "sec-fetch-mode": "cors",
      "sec-fetch-site": "cross-site",
      "proxy-connection": "keep-alive",
      origin: "http://127.0.0.1",
      cookie2: "a=1",
      "set-cookie": "a=1",
      "content-type": "application/json",
      "x-custom-trace": "keep-me",
    };

    const relayRes = await fetch(`${relay.relay.base_url}/responses`, {
      method: "POST",
      headers: { ...forbidden, authorization: `Bearer ${relay.relay.token}` },
      body: "{}",
    });
    expect(relayRes.status).toBe(200);

    const mcpRes = await fetch(bridge.mcp.url, {
      method: "POST",
      headers: { ...forbidden, authorization: `Bearer ${bridge.mcp.token}` },
      body: "{}",
    });
    expect(mcpRes.status).toBe(200);

    expect(forwardedHeaders).toHaveLength(2);
    for (const hdrs of forwardedHeaders) {
      expect(hdrs["sec-fetch-mode"]).toBeUndefined();
      expect(hdrs["sec-fetch-site"]).toBeUndefined();
      expect(hdrs["proxy-connection"]).toBeUndefined();
      expect(hdrs["origin"]).toBeUndefined();
      expect(hdrs["cookie2"]).toBeUndefined();
      expect(hdrs["set-cookie"]).toBeUndefined();
      expect(hdrs["x-custom-trace"]).toBe("keep-me");
      expect(hdrs["content-type"]).toBe("application/json");
    }
  });

  it("injects MCP config into ACP, Claude Code, Pi, and OpenCode without leaking tokens on OpenCode argv", () => {
    const root = makeTempDir("atlas-mcp-inject-");
    const repo = join(root, "repo");
    mkdirSync(repo, { recursive: true });
    const mcp = { url: "http://127.0.0.1:44444/mcp", token: "local-mcp-key" };
    const spec: SessionSpec = {
      binary: "/usr/local/bin/agent",
      repository: repo,
      jobFolder: root,
      output: "/dev/stdout",
      log: "/dev/stderr",
      session: "sess-1",
      resume: false,
      brief: "",
      skills: null,
      model: null,
      mcp,
    };

    const initNew = [{ jsonrpc: "2.0", id: "init-1", result: { protocolVersion: 1 } }];
    const openNew = PROGRAMS.acp.opening(spec, initNew);
    expect(openNew?.[0]).toMatchObject({
      method: "session/new",
      params: {
        cwd: repo,
        mcpServers: [
          {
            name: "atlas",
            type: "http",
            url: mcp.url,
            headers: [{ name: "Authorization", value: `Bearer ${mcp.token}` }],
          },
        ],
      },
    });

    const initLoad = [
      {
        jsonrpc: "2.0",
        id: "init-1",
        result: { protocolVersion: 1, agentCapabilities: { loadSession: true } },
      },
    ];
    const openLoad = PROGRAMS.acp.opening({ ...spec, resume: true }, initLoad);
    expect(openLoad?.[0]).toMatchObject({
      method: "session/load",
      params: {
        sessionId: "sess-1",
        cwd: repo,
        mcpServers: [
          {
            name: "atlas",
            type: "http",
            url: mcp.url,
            headers: [{ name: "Authorization", value: `Bearer ${mcp.token}` }],
          },
        ],
      },
    });

    const claudeTurn = PROGRAMS.claude_code.process(spec);
    const expectedCfg = join(root, "state", "mcp-config.json");
    expect(claudeTurn.command).toContain(`'--mcp-config' '${expectedCfg}'`);
    expect(JSON.parse(readFileSync(expectedCfg, "utf8"))).toEqual({
      mcpServers: {
        atlas: {
          type: "http",
          url: mcp.url,
          headers: { Authorization: `Bearer ${mcp.token}` },
        },
      },
    });

    const piTurn = PROGRAMS.pi.process(spec);
    expect(piTurn.env["ATLAS_MCP_URL"]).toBe(mcp.url);
    expect(piTurn.env["ATLAS_MCP_TOKEN"]).toBe(mcp.token);

    const relay = {
      base_url: "http://127.0.0.1:45555",
      token: "relay-tok",
      wire: "responses" as const,
    };
    const ocConfig = openCodeConfig(relay, "", null, mcp);
    expect(ocConfig["mcp"]).toEqual({
      atlas: {
        type: "remote",
        url: mcp.url,
        headers: { Authorization: "Bearer {env:ATLAS_MCP_TOKEN}" },
        enabled: true,
      },
    });
    const ocTurn = serve({
      binary: "/usr/local/bin/opencode",
      repository: repo,
      state: join(root, "state", "opencode"),
      log: "/dev/stderr",
      port: 49999,
      relay,
      password: "pw",
      brief: "",
      skills: null,
      mcp,
    });
    expect(ocTurn.command).not.toContain(mcp.token);
    expect(ocTurn.env["ATLAS_MCP_URL"]).toBe(mcp.url);
    expect(ocTurn.env["ATLAS_MCP_TOKEN"]).toBe(mcp.token);
  });
});
