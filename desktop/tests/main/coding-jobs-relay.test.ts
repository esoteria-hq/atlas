// Managed Pi sandbox readability and loopback Model Relay E2E tests for local Pi and ACP jobs.
import { createServer } from "node:http";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { boxEnvironment, jobBoxProfile } from "../../src/main/coding-jobs/box";
import { localCodingJobs } from "../../src/main/coding-jobs/jobs";
import { linuxBoxArgs } from "../../src/main/coding-jobs/linux-box";
import type { Look } from "../../src/main/coding-jobs/look";

describe("managed Pi sandbox and loopback Model Relay for local harnesses", () => {
  it("allows reading the managed Pi install directory inside macOS and Linux sandboxes while hiding Atlas app data", () => {
    const home = "/Users/dana";
    const userData = `${home}/Library/Application Support/Atlas`;
    const piDir = `${userData}/pi`;
    const folder = `${home}/Atlas/coding-jobs/job-0123456789abcdef01234567`;

    const macProfile = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [userData, `${home}/.atlas`],
      programs: [`${userData}/coding-agent`, piDir],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "pi",
    });
    expect(macProfile).toContain(`(subpath "${piDir}")`);
    expect(macProfile.lastIndexOf(`(subpath "${piDir}")`)).toBeGreaterThan(
      macProfile.indexOf("deny file-read*"),
    );

    const linuxHome = "/home/dana";
    const linuxUserData = `${linuxHome}/.config/Atlas`;
    const linuxPiDir = `${linuxUserData}/pi`;
    const existing = new Set([linuxPiDir, `${linuxHome}/.pi`]);
    const look: Look = {
      found: (path) => (existing.has(path) ? { real: path, folder: true } : null),
      names: () => [],
    };
    const args = linuxBoxArgs(
      {
        folder: `${linuxHome}/Atlas/coding-jobs/job-0123456789abcdef01234567`,
        home: linuxHome,
        accountHome: linuxHome,
        atlasFolders: [linuxUserData, `${linuxHome}/.atlas`],
        programs: [`${linuxUserData}/coding-agent`, linuxPiDir],
        ownTemp: "/tmp/atlas-0123456789ab",
        agent: "pi",
        path: "/usr/bin",
      },
      look,
    );
    const bindIndex = args.indexOf("--ro-bind");
    expect(bindIndex).toBeGreaterThanOrEqual(0);
    expect(args).toContain(linuxPiDir);
    expect(args).not.toContain(linuxUserData);
    expect(args).toContain(`${linuxHome}/.pi`);
  });

  it("isolates relayed local Pi from ~/.pi and host provider API keys while preserving them for unrelayed Pi", () => {
    const home = "/Users/dana";
    const userData = `${home}/Library/Application Support/Atlas`;
    const folder = `${home}/Atlas/coding-jobs/job-0123456789abcdef01234567`;

    const relayedMac = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [userData, `${home}/.atlas`],
      programs: [`${userData}/pi`],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "pi",
      relayed: true,
    });
    expect(relayedMac).toMatch(/deny file-read\*.*\.\[pP\]\[iI\]/);
    expect(relayedMac).not.toMatch(new RegExp(`allow file-write\\*[^\\n]*${home}/\\.pi`));

    const linuxHome = "/home/dana";
    const linuxPiDir = `${linuxHome}/.config/Atlas/pi`;
    const existing = new Set([linuxPiDir, `${linuxHome}/.pi`]);
    const look: Look = {
      found: (path) => (existing.has(path) ? { real: path, folder: true } : null),
      names: () => [],
    };
    const relayedLinux = linuxBoxArgs(
      {
        folder: `${linuxHome}/Atlas/coding-jobs/job-0123456789abcdef01234567`,
        home: linuxHome,
        accountHome: linuxHome,
        atlasFolders: [`${linuxHome}/.config/Atlas`, `${linuxHome}/.atlas`],
        programs: [linuxPiDir],
        ownTemp: "/tmp/atlas-0123456789ab",
        agent: "pi",
        path: "/usr/bin",
        relayed: true,
      },
      look,
    );
    expect(relayedLinux).not.toContain(`${linuxHome}/.pi`);

    const hostEnv = {
      HOME: home,
      PATH: "/usr/bin",
      OPENAI_API_KEY: "sk-host-secret",
      ANTHROPIC_API_KEY: "sk-ant-host-secret",
      PI_API_KEY: "pi-host-secret",
    };
    const places = { state: `${folder}/state`, temp: "/tmp/t", excludes: `${folder}/excludes` };
    const relayedEnv = boxEnvironment(hostEnv, "pi", places, null, true);
    expect(relayedEnv.OPENAI_API_KEY).toBeUndefined();
    expect(relayedEnv.ANTHROPIC_API_KEY).toBeUndefined();
    expect(relayedEnv.PI_API_KEY).toBeUndefined();

    const directEnv = boxEnvironment(hostEnv, "pi", places, null, false);
    expect(directEnv.OPENAI_API_KEY).toBe("sk-host-secret");
    expect(directEnv.ANTHROPIC_API_KEY).toBe("sk-ant-host-secret");
    expect(directEnv.PI_API_KEY).toBe("pi-host-secret");
  });

  it.runIf(process.platform !== "win32")(
    "forwards Model Relay to auto-installed Pi without leaking the real relay token into the sandbox",
    async () => {
      const tempRoot = mkdtempSync(join(tmpdir(), "atlas-pi-relay-e2e-"));
      const receivedAuth: string[] = [];
      const receivedUrls: string[] = [];
      const relayServer = createServer((req, res) => {
        receivedAuth.push(req.headers.authorization ?? "");
        receivedUrls.push(req.url ?? "");
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ ok: true }));
      });
      await new Promise<void>((resolve) => relayServer.listen(0, "127.0.0.1", resolve));
      const address = relayServer.address();
      const port = typeof address === "object" && address ? address.port : 0;

      try {
        const home = join(tempRoot, "home");
        const managedBin = join(tempRoot, "managed-pi");
        mkdirSync(home, { recursive: true });
        mkdirSync(managedBin, { recursive: true });
        const piPath = join(managedBin, "pi");
        writeFileSync(
          piPath,
          `#!/usr/bin/env python3
import json, os, sys, urllib.request
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

agent_dir = os.environ["PI_CODING_AGENT_DIR"]
token = os.environ["CODING_JOB_TOKEN"]
models = json.loads(Path(agent_dir, "models.json").read_text())
base_url = models["providers"]["atlas"]["baseUrl"]
Path("env-check.json").write_text(json.dumps({
    "token": token,
    "base_url": base_url,
    "api": models["providers"]["atlas"]["api"],
    "offline": os.environ.get("PI_OFFLINE"),
    "telemetry": os.environ.get("PI_TELEMETRY"),
    "argv": sys.argv[1:],
}))
req = urllib.request.Request(
    base_url + "/responses",
    data=b"{}",
    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
)
with urllib.request.urlopen(req) as resp:
    assert resp.status == 200

for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    if msg.get("type") == "prompt":
        emit({"id": msg.get("id"), "type": "response", "command": "prompt", "success": True})
        emit({"type": "agent_start"})
        emit({"type": "tool_execution_start", "toolName": "bash", "args": {"command": "echo ok"}})
        emit({"type": "tool_execution_end", "toolName": "bash", "isError": False, "result": {"content": [{"type": "text", "text": "ok-from-pi"}]}})
        emit({"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": "Pi relayed done."}]}})
        emit({"type": "agent_end", "messages": [], "willRetry": False})
`,
        );
        chmodSync(piPath, 0o755);

        let managedInstallCalls = 0;
        let resolveEnded!: () => void;
        const done = new Promise<void>((resolve) => {
          resolveEnded = resolve;
        });
        const jobs = localCodingJobs({
          home,
          shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
          env: { ...process.env, HOME: home, PATH: "/usr/bin:/bin" },
          openCode: async () => "/nonexistent/opencode",
          pi: async () => {
            managedInstallCalls += 1;
            return piPath;
          },
          offLimits: () => false,
          paths: { temps: tempRoot },
          ended: () => resolveEnded(),
        });

        const jobId = "job-3333333333333333";
        await jobs.handlers["coding.start"]({
          job_id: jobId,
          agent: "pi",
          repo: null,
          work_branch: `atlas/${jobId}`,
          title: "Pi relay test",
          prompt: "Use relay",
          brief: "Use Atlas relay.",
          relay: {
            base_url: `http://127.0.0.1:${port}/v1`,
            token: "real-engine-token-secret",
            wire: "responses",
          },
        });
        await done;

        expect(managedInstallCalls).toBe(1);
        const status = await jobs.handlers["coding.status"]({ job_id: jobId });
        expect(status.state).toBe("done");
        expect(status.summary).toBe("Pi relayed done.");

        const check = JSON.parse(
          readFileSync(join(home, "Atlas/coding-jobs", jobId, "repo/env-check.json"), "utf8"),
        ) as {
          token: string;
          base_url: string;
          api: string;
          offline: string;
          telemetry: string;
          argv: string[];
        };
        expect(check.token).not.toBe("real-engine-token-secret");
        expect(check.base_url).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/);
        expect(check.api).toBe("openai-responses");
        expect(check.offline).toBe("1");
        expect(check.telemetry).toBe("0");
        expect(check.argv).toContain("--provider");
        expect(check.argv).toContain("--offline");
        expect(receivedAuth).toEqual(["Bearer real-engine-token-secret"]);
        expect(receivedUrls).toEqual(["/v1/responses"]);

        const transcript = await jobs.handlers["coding.transcript"]({ job_id: jobId });
        expect(
          transcript.entries.some((entry) =>
            (entry.tools ?? []).some((tool) => tool.output === "ok-from-pi"),
          ),
        ).toBe(true);
      } finally {
        relayServer.close();
        rmSync(tempRoot, { recursive: true, force: true });
      }
    },
    15_000,
  );

  it.runIf(process.platform !== "win32")(
    "forwards Model Relay to ACP jobs, respects user secret precedence, and ignores -32601 on session/set_model",
    async () => {
      const tempRoot = mkdtempSync(join(tmpdir(), "atlas-acp-relay-e2e-"));
      const receivedAuth: string[] = [];
      const receivedUrls: string[] = [];
      const relayServer = createServer((req, res) => {
        receivedAuth.push(req.headers.authorization ?? "");
        receivedUrls.push(req.url ?? "");
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ ok: true }));
      });
      await new Promise<void>((resolve) => relayServer.listen(0, "127.0.0.1", resolve));
      const address = relayServer.address();
      const port = typeof address === "object" && address ? address.port : 0;

      try {
        const home = join(tempRoot, "home");
        const bin = join(tempRoot, "bin");
        mkdirSync(home, { recursive: true });
        mkdirSync(bin, { recursive: true });
        const acpPath = join(bin, "fake-acp-relay");
        writeFileSync(
          acpPath,
          `#!/usr/bin/env python3
import json, os, sys, urllib.request
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

sid = "desk-acp-relay"
seen_methods = []
for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    method = msg.get("method")
    req_id = msg.get("id")
    seen_methods.append(method)
    if method == "initialize":
        emit({"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": 1}})
    elif method == "session/new":
        emit({"jsonrpc": "2.0", "id": req_id, "result": {"sessionId": sid}})
    elif method == "session/set_model":
        emit({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found"}})
    elif method == "session/prompt":
        Path("acp-env.json").write_text(json.dumps({
            "methods": seen_methods,
            "ANTHROPIC_BASE_URL": os.environ.get("ANTHROPIC_BASE_URL"),
            "ANTHROPIC_API_KEY": os.environ.get("ANTHROPIC_API_KEY"),
            "OPENAI_BASE_URL": os.environ.get("OPENAI_BASE_URL"),
            "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY"),
        }))
        if os.environ.get("ANTHROPIC_BASE_URL") and os.environ.get("ANTHROPIC_API_KEY"):
            req = urllib.request.Request(
                os.environ["ANTHROPIC_BASE_URL"] + "/v1/messages",
                data=b"{}",
                headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req) as resp:
                assert resp.status == 200
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": sid,
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc-1",
                    "title": "Check",
                    "status": "running",
                    "rawInput": {"command": "ls"},
                },
            },
        })
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": sid,
                "update": {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "tc-1",
                    "status": "completed",
                    "rawOutput": "acp-tool-output-ok",
                },
            },
        })
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": sid,
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "ACP relay done."},
                },
            },
        })
        emit({"jsonrpc": "2.0", "id": req_id, "result": {"stopReason": "end_turn"}})
`,
        );
        chmodSync(acpPath, 0o755);

        const ended = new Map<string, () => void>();
        const waitFor = (jobId: string) =>
          new Promise<void>((resolve) => {
            ended.set(jobId, resolve);
          });
        const jobs = localCodingJobs({
          home,
          shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
          env: { ...process.env, HOME: home, PATH: `${bin}:/usr/bin:/bin` },
          openCode: async () => "/nonexistent/opencode",
          offLimits: () => false,
          paths: { temps: tempRoot },
          ended: (job) => ended.get(job.job_id)?.(),
        });

        const relayJobId = "job-4444444444444444";
        const relayDone = waitFor(relayJobId);
        await jobs.handlers["coding.start"]({
          job_id: relayJobId,
          agent: "acp",
          repo: null,
          work_branch: `atlas/${relayJobId}`,
          title: "ACP relay messages test",
          prompt: "Use anthropic relay",
          brief: "",
          model: "claude-sonnet-4",
          harness: { id: "goose", name: "Goose", command: acpPath, args: [], state_dirs: [] },
          relay: {
            base_url: `http://127.0.0.1:${port}/model-relay/prof/v1`,
            token: "real-acp-relay-token",
            wire: "messages",
          },
        });
        await relayDone;

        const relayStatus = await jobs.handlers["coding.status"]({ job_id: relayJobId });
        expect(relayStatus.state).toBe("done");
        expect(relayStatus.summary).toBe("ACP relay done.");
        const relayEnv = JSON.parse(
          readFileSync(join(home, "Atlas/coding-jobs", relayJobId, "repo/acp-env.json"), "utf8"),
        ) as {
          methods: string[];
          ANTHROPIC_BASE_URL: string | null;
          ANTHROPIC_API_KEY: string | null;
        };
        expect(relayEnv.methods).toContain("session/set_model");
        expect(relayEnv.ANTHROPIC_BASE_URL).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/);
        expect(relayEnv.ANTHROPIC_API_KEY).toBeTruthy();
        expect(relayEnv.ANTHROPIC_API_KEY).not.toBe("real-acp-relay-token");
        expect(receivedAuth).toEqual(["Bearer real-acp-relay-token"]);
        expect(receivedUrls).toEqual(["/model-relay/prof/v1/messages"]);

        const relayTranscript = await jobs.handlers["coding.transcript"]({ job_id: relayJobId });
        expect(
          relayTranscript.entries.some((entry) =>
            (entry.tools ?? []).some((tool) => tool.output === "acp-tool-output-ok"),
          ),
        ).toBe(true);

        const secretJobId = "job-5555555555555555";
        const secretDone = waitFor(secretJobId);
        await jobs.handlers["coding.start"]({
          job_id: secretJobId,
          agent: "acp",
          repo: null,
          work_branch: `atlas/${secretJobId}`,
          title: "ACP user secret precedence test",
          prompt: "Use user secret",
          brief: "",
          harness: { id: "goose", name: "Goose", command: acpPath, args: [], state_dirs: [] },
          secrets: { OPENAI_API_KEY: "sk-user-own-key" },
          relay: {
            base_url: `http://127.0.0.1:${port}/v1`,
            token: "real-acp-relay-token-2",
            wire: "responses",
          },
        });
        await secretDone;

        const secretEnv = JSON.parse(
          readFileSync(join(home, "Atlas/coding-jobs", secretJobId, "repo/acp-env.json"), "utf8"),
        ) as {
          OPENAI_BASE_URL: string | null;
          OPENAI_API_KEY: string | null;
        };
        expect(secretEnv.OPENAI_API_KEY).toBe("sk-user-own-key");
        expect(secretEnv.OPENAI_BASE_URL).toBeNull();
      } finally {
        relayServer.close();
        rmSync(tempRoot, { recursive: true, force: true });
      }
    },
    15_000,
  );
});
