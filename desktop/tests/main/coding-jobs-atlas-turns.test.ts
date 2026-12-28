import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { served, tell } from "../../src/main/coding-jobs/atlas-agent-turns";
import { REPOSITORY, STATE } from "../../src/main/coding-jobs/box";
import { initialKept, type Live, type TurnPorts } from "../../src/main/coding-jobs/turn";

const FAKE_OPENCODE = `
const http = require("node:http");
const mode = process.env.FAKE_MODE || "crash-after-resume";
const portIndex = process.argv.indexOf("--port");
const port = Number(process.argv[portIndex + 1]);
let prompts = 0;
let active = {};
let outcome = null;
let eventStreams = 0;
let heldPromptRes = null;
let firstStreamRes = null;
let firstTurnSettledOnce = false;

const json = (res, body) => {
  res.writeHead(200, { "content-type": "application/json" });
  res.end(JSON.stringify(body));
};

const server = http.createServer((req, res) => {
  const url = req.url || "";
  if (req.method === "GET" && url === "/api/session/active") {
    return json(res, { data: active });
  }
  if (req.method === "POST" && url === "/api/session") {
    return json(res, { data: { id: "s1" } });
  }
  if (req.method === "GET" && url === "/api/session/s1/inbox") {
    return json(res, { data: [] });
  }
  if (req.method === "GET" && url === "/api/session/s1") {
    const reply = { data: { outcome } };
    if (!firstTurnSettledOnce && outcome === "succeeded" && heldPromptRes) {
      firstTurnSettledOnce = true;
      setTimeout(() => {
        if (mode === "crash-after-resume") {
          active = { s1: true };
          outcome = null;
        } else if (mode === "failed-after-tell") {
          active = {};
          outcome = "failed";
        }
        const finish = heldPromptRes;
        heldPromptRes = null;
        json(finish, { ok: true });
      }, 20);
    }
    return json(res, reply);
  }
  if (req.method === "GET" && url.startsWith("/api/session/s1/message")) {
    const messages =
      mode === "failed-after-tell"
        ? [{ type: "assistant", error: { message: "Follow-up turn failed." } }]
        : [];
    return json(res, { data: messages });
  }
  if (req.method === "POST" && url === "/api/session/s1/prompt") {
    prompts += 1;
    if (prompts === 1) {
      active = { s1: true };
      return json(res, { ok: true });
    }
    heldPromptRes = res;
    if (firstStreamRes) {
      active = {};
      outcome = "succeeded";
      firstStreamRes.write('data: {"type":"session.execution.succeeded","data":{"sessionID":"s1"}}\\n\\n');
    }
    return;
  }
  if (req.method === "GET" && url === "/api/event") {
    eventStreams += 1;
    if (eventStreams === 2 && mode === "crash-after-resume") {
      res.destroy();
      setTimeout(() => process.exit(1), 5);
      return;
    }
    res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
    res.write(": connected\\n\\n");
    firstStreamRes = res;
    if (heldPromptRes) {
      active = {};
      outcome = "succeeded";
      res.write('data: {"type":"session.execution.succeeded","data":{"sessionID":"s1"}}\\n\\n');
    }
    return;
  }
  res.writeHead(404);
  res.end();
});
server.listen(port, "127.0.0.1");
`;

function harness(mode: "crash-after-resume" | "failed-after-tell") {
  const folder = mkdtempSync(join(tmpdir(), "atlas-turns-"));
  mkdirSync(join(folder, REPOSITORY), { recursive: true });
  mkdirSync(join(folder, STATE), { recursive: true });
  const script = join(folder, "fake-opencode.cjs");
  writeFileSync(script, FAKE_OPENCODE);

  const kept = initialKept(
    {
      job_id: "job-atlas-turns",
      agent: "atlas",
      repo: null,
      work_branch: "atlas/turns",
      title: "Test turns",
      brief: "",
      prompt: "First turn",
      relay: { base_url: "http://127.0.0.1:9/v1", token: "secret", wire: "responses" },
    },
    "http://127.0.0.1:9/v1",
    null,
  );

  const state: Live = {
    kept,
    child: null,
    served: null,
    session: null,
    pending: [],
    halted: null,
    waiting: false,
    interrupting: false,
    ending: false,
    telling: Promise.resolve(),
    done: Promise.resolve(),
  };

  const ports: TurnPorts = {
    folderOf: () => folder,
    keep: () => {},
    spawnBoxed: async ({ command, added }) => {
      const port = /--port\s+(\d+)/.exec(command)?.[1];
      if (!port) throw new Error(`missing --port in command: ${command}`);
      return spawn(process.execPath, [script, "--port", port], {
        env: { ...process.env, ...added, FAKE_MODE: mode },
        stdio: "ignore",
      });
    },
    take: (_kept, ask) => ({ text: ask.prompt, files: [], shown: [] }),
    stop: async (pid) => {
      try {
        process.kill(pid, "SIGTERM");
      } catch {
        // Already exited.
      }
    },
    skills: undefined,
    relayOf: () => ({ base_url: "http://127.0.0.1:9/v1", token: "secret", wire: "responses" }),
    secretsOf: () => undefined,
    keepMessages: () => {},
  };

  const cleanup = () => rmSync(folder, { recursive: true, force: true });
  return { kept, state, ports, binary: script, cleanup };
}

async function waitForServed(state: Live): Promise<void> {
  const deadline = Date.now() + 15_000;
  while (state.served === null) {
    if (Date.now() > deadline) throw new Error("server never became ready");
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

describe("Atlas coding agent turns", { timeout: 20_000 }, () => {
  it("reports failure when OpenCode crashes during a follow-up turn resumed after initial success", async () => {
    const { kept, state, ports, binary, cleanup } = harness("crash-after-resume");
    try {
      const running = served(ports, kept, state, binary, {
        text: "First turn",
        files: [],
        shown: [],
      });
      await waitForServed(state);
      const told = tell(ports, kept, state, { prompt: "Second turn" }, "queue");
      const outcome = await running;
      await told;

      expect(outcome.state).toBe("failed");
      expect(outcome.error).toContain("stopped working");
    } finally {
      cleanup();
    }
  });

  it("uses the re-checked settled outcome when a concurrent follow-up fails before ending", async () => {
    const { kept, state, ports, binary, cleanup } = harness("failed-after-tell");
    try {
      const running = served(ports, kept, state, binary, {
        text: "First turn",
        files: [],
        shown: [],
      });
      await waitForServed(state);
      const told = tell(ports, kept, state, { prompt: "Second turn" }, "queue");
      const outcome = await running;
      await told;

      expect(outcome.state).toBe("failed");
      expect(outcome.error).toBe("Follow-up turn failed.");
    } finally {
      cleanup();
    }
  });
});
