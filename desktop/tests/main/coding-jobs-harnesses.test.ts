// Sandbox isolation, protocol drivers (Pi and ACP), and command probing for open-source coding
// harnesses on macOS and Linux.
import { execFileSync } from "node:child_process";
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
});
