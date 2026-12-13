// Sandbox isolation, protocol drivers (Pi and ACP), and command probing for open-source coding
// harnesses on macOS and Linux.
import { execFileSync } from "node:child_process";
import { createServer } from "node:http";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { boxEnvironment, jobBoxProfile } from "../../src/main/coding-jobs/box";
import {
  isSafeHarnessStateDir,
  safeHarnessStateDirs,
} from "../../src/main/coding-jobs/harness-sandbox";
import { localCodingJobs } from "../../src/main/coding-jobs/jobs";
import { linuxBoxArgs } from "../../src/main/coding-jobs/linux-box";
import type { Look } from "../../src/main/coding-jobs/look";
import { acpProgram } from "../../src/main/coding-jobs/acp-program";
import { piProgram } from "../../src/main/coding-jobs/pi-program";
import { giveSkills } from "../../src/main/coding-jobs/skills";

const FAKE_PI = `#!/usr/bin/env python3
import json, sys
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

continued = "--continue" in sys.argv[1:]
for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    if msg.get("type") in ("prompt", "steer"):
        text = msg.get("message", "")
        emit({"id": msg.get("id"), "type": "response", "command": msg["type"], "success": True})
        emit({"type": "agent_start"})
        emit({"type": "tool_execution_start", "toolName": "write", "args": {"path": "pi.txt"}})
        Path("pi.txt").write_text(("continued:" if continued else "first:") + text + "\\n")
        emit({"type": "tool_execution_end", "toolName": "write", "isError": False})
        reply = f"Pi desktop done: {text}"
        emit({"type": "message_end", "message": {"role": "user", "content": text}})
        emit({"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": reply}]}})
        emit({"type": "agent_end", "messages": [], "willRetry": False})
`;

const FAKE_ACP = `#!/usr/bin/env python3
import json, sys
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

sid = "desk-acp-1"
for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    method = msg.get("method")
    req_id = msg.get("id")
    if method == "initialize":
        emit({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": True}},
        })
    elif method in ("session/new", "session/load"):
        emit({"jsonrpc": "2.0", "id": req_id, "result": {"sessionId": sid}})
    elif method == "session/prompt":
        prompt_text = msg["params"]["prompt"][0]["text"]
        emit({
            "jsonrpc": "2.0",
            "id": "perm-desk-1",
            "method": "session/request_permission",
            "params": {
                "sessionId": sid,
                "title": "Write acp.txt",
                "options": [{"optionId": "allow-1", "kind": "allow_once", "name": "Allow"}],
            },
        })
        reply = json.loads(sys.stdin.readline())
        assert reply["result"]["outcome"]["optionId"] == "allow-1"
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": sid,
                "update": {
                    "sessionUpdate": "tool_call",
                    "toolCallId": "tc-1",
                    "title": "Write acp.txt",
                    "status": "completed",
                    "rawInput": {"path": "acp.txt"},
                },
            },
        })
        Path("acp.txt").write_text(prompt_text + "\\n")
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": sid,
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "ACP desktop done."},
                },
            },
        })
        emit({"jsonrpc": "2.0", "id": req_id, "result": {"stopReason": "end_turn"}})
`;

describe("open-source coding harness sandboxes and drivers", () => {
  it("validates custom ACP stateDirs and rejects protected roots", () => {
    expect(isSafeHarnessStateDir(".config/goose")).toBe(true);
    expect(isSafeHarnessStateDir(".cline")).toBe(true);
    expect(isSafeHarnessStateDir(".kimi")).toBe(true);
    for (const bad of [
      "",
      "/etc",
      ".ssh",
      ".aws",
      ".config",
      ".local",
      ".config/gh",
      ".config/git",
      ".claude",
      ".codex",
      ".pi",
      ".env",
      "../.ssh",
      "Documents",
    ]) {
      expect(isSafeHarnessStateDir(bad), bad).toBe(false);
    }
    expect(safeHarnessStateDirs([".config/goose", ".ssh", ".config/goose", ".cline"])).toEqual([
      ".config/goose",
      ".cline",
    ]);
  });

  it("isolates Pi and ACP folders on macOS and Linux sandboxes", () => {
    const home = "/Users/dana";
    const folder = `${home}/Atlas/coding-jobs/job-0123456789abcdef01234567`;
    const piProfile = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [`${home}/.atlas`],
      programs: [],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "pi",
    });
    expect(piProfile).toContain(`(subpath "${home}/.pi")`);
    expect(piProfile).toMatch(/deny file-read\*.*\[cC\]\[lL\]\[aA\]\[uU\]\[dD\]\[eE\]/);
    expect(piProfile).toMatch(/deny file-read\*.*\[cC\]\[oO\]\[dD\]\[eE\]\[xX\]/);

    const acpProfile = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [`${home}/.atlas`],
      programs: [],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "acp",
      stateDirs: [".config/goose", ".ssh"],
    });
    expect(acpProfile).toContain(`(subpath "${home}/.config/goose")`);
    expect(acpProfile).not.toContain(`(allow file-write* (subpath "${home}/.ssh"))`);

    const env = boxEnvironment(
      {
        PATH: "/usr/bin",
        ANTHROPIC_API_KEY: "sk-ant-1",
        OPENAI_API_KEY: "sk-open-1",
        GITHUB_TOKEN: "ghp_secret",
        AWS_SECRET_ACCESS_KEY: "aws_secret",
      },
      "acp",
      { state: "/tmp/s", temp: "/tmp/t", excludes: "/tmp/e" },
      null,
    );
    expect(env["ANTHROPIC_API_KEY"]).toBe("sk-ant-1");
    expect(env["OPENAI_API_KEY"]).toBe("sk-open-1");
    expect(env["GITHUB_TOKEN"]).toBeUndefined();
    expect(env["AWS_SECRET_ACCESS_KEY"]).toBeUndefined();

    const linuxHome = "/home/dana";
    const existing = new Set([
      `${linuxHome}/.config/goose`,
      `${linuxHome}/.pi`,
      `${linuxHome}/.claude`,
      `${linuxHome}/.ssh`,
    ]);
    const look: Look = {
      found: (path) => (existing.has(path) ? { real: path, folder: true } : null),
      names: () => [],
    };
    const acpLinuxArgs = linuxBoxArgs(
      {
        folder: `${linuxHome}/Atlas/coding-jobs/job-0123456789abcdef01234567`,
        home: linuxHome,
        accountHome: linuxHome,
        atlasFolders: [`${linuxHome}/.atlas`],
        programs: [],
        ownTemp: "/tmp/atlas-0123456789ab",
        agent: "acp",
        path: "/usr/bin",
        stateDirs: [".config/goose", ".ssh"],
      },
      look,
    );
    expect(acpLinuxArgs).toContain(`${linuxHome}/.config/goose`);
    expect(acpLinuxArgs).not.toContain(`${linuxHome}/.pi`);
    expect(acpLinuxArgs).not.toContain(`${linuxHome}/.claude`);
    expect(acpLinuxArgs).not.toContain(`${linuxHome}/.ssh`);
  });

  it.runIf(process.platform !== "win32")(
    "runs Pi coding jobs end-to-end and answers coding.check",
    async () => {
      const tempRoot = mkdtempSync(join(tmpdir(), "atlas-pi-test-"));
      try {
        const home = join(tempRoot, "home");
        const bin = join(tempRoot, "bin");
        mkdirSync(home, { recursive: true });
        mkdirSync(bin, { recursive: true });
        const piPath = join(bin, "pi");
        writeFileSync(piPath, FAKE_PI);
        chmodSync(piPath, 0o755);

        let resolveEnded!: () => void;
        const piDone = new Promise<void>((resolve) => {
          resolveEnded = resolve;
        });
        const opened: string[] = [];
        const skillsSource = join(tempRoot, "skills");
        mkdirSync(join(skillsSource, "tdd"), { recursive: true });
        writeFileSync(join(skillsSource, "tdd", "SKILL.md"), "# TDD skill\n");
        const jobs = localCodingJobs({
          home,
          shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
          env: { ...process.env, HOME: home, PATH: `${bin}:${process.env["PATH"] ?? ""}` },
          openCode: async () => "/nonexistent/opencode",
          offLimits: () => false,
          paths: { skills: skillsSource, temps: tempRoot },
          host: {
            openFolder: async (folder) => {
              opened.push(folder);
              return true;
            },
          },
          ended: () => resolveEnded(),
        });

        const checked = await jobs.handlers["coding.check"]({
          commands: ["pi", piPath, "definitely-not-installed-xyz", "bad;cmd"],
        });
        expect(checked.installed).toEqual({
          pi: true,
          [piPath]: true,
          "definitely-not-installed-xyz": false,
          "bad;cmd": false,
        });

        const piJobId = "job-1111111111111111";
        await jobs.handlers["coding.start"]({
          job_id: piJobId,
          agent: "pi",
          repo: null,
          work_branch: `atlas/${piJobId}`,
          title: "Pi test",
          prompt: "Create pi.txt",
          brief: "Write cleanly.",
        });
        await piDone;
        const piStatus = await jobs.handlers["coding.status"]({ job_id: piJobId });
        expect(piStatus.state).toBe("done");
        expect(piStatus.summary).toContain("Pi desktop done: Create pi.txt");
        expect(readFileSync(join(home, "Atlas/coding-jobs", piJobId, "repo/pi.txt"), "utf8")).toBe(
          "first:Create pi.txt\n",
        );
        expect(
          piProgram.refused([
            { type: "response", command: "prompt", success: false, error: "401 Invalid API key" },
          ]),
        ).toBe("bad_key");
      } finally {
        rmSync(tempRoot, { recursive: true, force: true });
      }
    },
    15_000,
  );

  it.runIf(process.platform !== "win32")(
    "runs custom ACP coding jobs end-to-end with permission auto-approval",
    async () => {
      const tempRoot = mkdtempSync(join(tmpdir(), "atlas-acp-test-"));
      try {
        const home = join(tempRoot, "home");
        const bin = join(tempRoot, "bin");
        mkdirSync(home, { recursive: true });
        mkdirSync(bin, { recursive: true });
        const acpPath = join(bin, "fake-goose");
        writeFileSync(acpPath, FAKE_ACP);
        chmodSync(acpPath, 0o755);

        let resolveEnded!: () => void;
        const acpDone = new Promise<void>((resolve) => {
          resolveEnded = resolve;
        });
        const opened: string[] = [];
        const skillsSource = join(tempRoot, "skills");
        mkdirSync(join(skillsSource, "tdd"), { recursive: true });
        writeFileSync(join(skillsSource, "tdd", "SKILL.md"), "# TDD skill\n");
        const jobs = localCodingJobs({
          home,
          shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
          env: { ...process.env, HOME: home, PATH: `${bin}:${process.env["PATH"] ?? ""}` },
          openCode: async () => "/nonexistent/opencode",
          offLimits: () => false,
          paths: { skills: skillsSource, temps: tempRoot },
          host: {
            openFolder: async (folder) => {
              opened.push(folder);
              return true;
            },
          },
          ended: () => resolveEnded(),
        });

        const acpJobId = "job-2222222222222222";
        await jobs.handlers["coding.start"]({
          job_id: acpJobId,
          agent: "acp",
          repo: null,
          work_branch: `atlas/${acpJobId}`,
          title: "ACP test",
          prompt: "Create acp.txt",
          brief: "Follow ACP brief.",
          harness: {
            id: "goose",
            name: "Goose",
            command: acpPath,
            args: ["acp"],
            state_dirs: [".config/goose"],
          },
        });
        await acpDone;
        const acpStatus = await jobs.handlers["coding.status"]({ job_id: acpJobId });
        expect(acpStatus.state).toBe("done");
        expect(acpStatus.summary).toContain("ACP desktop done.");
        const repoDir = join(home, "Atlas/coding-jobs", acpJobId, "repo");
        expect(readFileSync(join(repoDir, "acp.txt"), "utf8")).toContain("Follow ACP brief.");
        expect(existsSync(join(repoDir, ".agents/skills/tdd/SKILL.md"))).toBe(true);

        execFileSync("git", ["add", "acp.txt"], { cwd: repoDir });
        execFileSync(
          "git",
          ["-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "Add acp"],
          { cwd: repoDir },
        );
        const diff = await jobs.handlers["coding.diff"]({ job_id: acpJobId });
        expect((diff.files ?? []).some((each) => each.path === "acp.txt")).toBe(true);
        expect(diff.patch).toContain("Follow ACP brief.");
        expect(diff.truncated).toBe(false);

        const folderOpened = await jobs.handlers["coding.open_folder"]({ job_id: acpJobId });
        expect(folderOpened.opened).toBe(true);
        expect(opened).toEqual([repoDir]);

        const acpTranscript = await jobs.handlers["coding.transcript"]({ job_id: acpJobId });
        expect(
          acpTranscript.entries.some((entry) =>
            (entry.tools ?? []).some((tool) => tool.tool === "Write acp.txt"),
          ),
        ).toBe(true);

        expect(
          acpProgram.refused([
            { jsonrpc: "2.0", id: "sess-1", error: { code: -32000, message: "Auth required" } },
          ]),
        ).toBe("not_signed_in");
      } finally {
        rmSync(tempRoot, { recursive: true, force: true });
      }
    },
    15_000,
  );

  it("passes GOOGLE_API_KEY env and copies .agents/skills for Pi", () => {
    const tempRoot = mkdtempSync(join(tmpdir(), "atlas-pi-env-"));
    try {
      const env = boxEnvironment(
        {
          HOME: "/Users/dev",
          GOOGLE_API_KEY: "gem-key",
          OPENROUTER_API_KEY: "or-key",
          GITHUB_TOKEN: "ghp-nope",
        },
        "pi",
        { state: "/tmp/s", temp: "/tmp/t", excludes: "/tmp/e" },
        null,
      );
      expect(env["GOOGLE_API_KEY"]).toBe("gem-key");
      expect(env["OPENROUTER_API_KEY"]).toBe("or-key");
      expect(env["GITHUB_TOKEN"]).toBeUndefined();

      const from = join(tempRoot, "skills");
      const folder = join(tempRoot, "job");
      mkdirSync(join(from, "debug"), { recursive: true });
      mkdirSync(join(folder, "repo"), { recursive: true });
      writeFileSync(join(from, "debug", "SKILL.md"), "# Debug\n");
      giveSkills(from, folder, "pi");
      expect(existsSync(join(folder, "repo", ".agents", "skills", "debug", "SKILL.md"))).toBe(true);
    } finally {
      rmSync(tempRoot, { recursive: true, force: true });
    }
  });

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
