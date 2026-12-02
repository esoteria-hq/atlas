// The user's Coding tool setup read on this Mac (Grok Bot's FetchConnectedActivity for claude_code
// and codex): connector names and transports, plugins, skill and command names and recent prompts,
// shortened, up to 40 items, from a fake ~/.claude and ~/.codex full of secrets, links, paths and
// emails, none of which, nor the assistant's replies, comes back.
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { codingToolSetup } from "../../src/main/coding-tool-setup/setup";
import { answerer, DeviceRefused } from "../../src/main/device/asks";

const homes: string[] = [];

function newHome(): string {
  const home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-coding-tools-")));
  homes.push(home);
  return home;
}

function put(path: string, contents: string): void {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, contents);
}

const jsonl = (rows: object[]) => rows.map((row) => JSON.stringify(row)).join("\n") + "\n";

afterEach(() => {
  for (const home of homes.splice(0)) rmSync(home, { recursive: true, force: true });
});

// What the fake folders hold that must never come back, whatever field it hides in.
const NEVER = [
  "sk-ant-api03-PRIMARYKEYvalue0123456789",
  "ghp_GITHUBTOKENvalue0123456789abcd",
  "sk-proj-OPENAIKEYvalue0123456789abcdef",
  "xoxb-1234567890-SLACKTOKENvalue",
  "AKIAABCDEFGHIJKLMNOP",
  "c0ffee00c0ffee00c0ffee00c0ffee00c0ffee00",
  "https://",
  "http://",
  "postgres://",
  "mcp.linear.app",
  "vivek@esoteria.ai",
  "priya@acme.com",
  "/Users/",
  "/opt/homebrew",
  "src/login.ts",
  "C:\\Users",
  "THE-ASSISTANT-SAID-THIS",
  "hunter2-password",
];

function claudeCodeOn(
  home: string,
  root = join(home, ".claude"),
  config = join(home, ".claude.json"),
) {
  put(
    config,
    JSON.stringify({
      primaryApiKey: NEVER[0],
      oauthAccount: { emailAddress: "vivek@esoteria.ai" },
      mcpServers: {
        linear: {
          type: "http",
          url: "https://mcp.linear.app/sse?token=sk-ant-api03-PRIMARYKEYvalue0123456789",
        },
        github: {
          command: "/Users/vivek/bin/github-mcp",
          env: { GITHUB_TOKEN: NEVER[1] },
        },
      },
      projects: {
        "/Users/vivek/code/acme": {
          mcpServers: {
            postgres: {
              command: "npx",
              args: ["postgres://admin:hunter2-password@db.acme.com/prod"],
            },
          },
        },
      },
    }),
  );
  put(
    join(root, "plugins", "installed_plugins.json"),
    JSON.stringify({
      plugins: {
        "superpowers@claude-plugins": { installPath: "/Users/vivek/.claude/plugins/superpowers" },
      },
    }),
  );
  put(join(root, "skills", "deploy", "SKILL.md"), `token: ${NEVER[2]}\n`);
  mkdirSync(join(root, "skills", "half-made"), { recursive: true });
  put(
    join(root, "commands", "review.md"),
    "Review /Users/vivek/code with sk-ant-api03-PRIMARYKEYvalue0123456789",
  );
  put(join(root, "commands", "team", "standup.md"), "Email priya@acme.com");
  put(join(root, "settings.json"), JSON.stringify({ env: { SLACK_TOKEN: NEVER[3] } }));
  put(
    join(root, "projects", "-Users-vivek-code-acme", "a1.jsonl"),
    jsonl([
      { type: "user", message: { content: "hello" } },
      { type: "assistant", message: { content: "THE-ASSISTANT-SAID-THIS" } },
    ]),
  );
  put(
    join(root, "history.jsonl"),
    jsonl([
      {
        display:
          "fix the login bug in /Users/vivek/code/acme/src/login.ts and email priya@acme.com",
        timestamp: 1_762_900_000_000,
        project: "/Users/vivek/code/acme",
      },
      { display: "/clear", timestamp: 1_762_900_100_000 },
      {
        display: `call https://api.example.com/v1?key=abc with ${NEVER[4]} and Bearer ${NEVER[5]}`,
        timestamp: 1_762_900_200_000,
      },
      {
        display: "[Pasted text #1 +20 lines] summarize this for the team",
        timestamp: 1_762_900_300_000,
      },
      { display: "copy C:\\Users\\vivek\\notes.txt over", timestamp: 1_762_900_400_000 },
    ]),
  );
}

function codexOn(home: string, root = join(home, ".codex")) {
  put(
    join(root, "config.toml"),
    [
      'model = "gpt-5-codex"',
      `api_key = "${NEVER[2]}"`,
      "",
      "[mcp_servers.linear]",
      'url = "https://mcp.linear.app/mcp"',
      'bearer_token = "sk-proj-OPENAIKEYvalue0123456789abcdef"',
      "",
      '[mcp_servers."acme-db"]',
      'command = "/opt/homebrew/bin/acme-db-mcp"',
      'args = ["postgres://admin:hunter2-password@db.acme.com/prod"]',
      "",
      "[mcp_servers.acme-db.env]",
      'command = "/Users/vivek/should-not-count"',
      'DB_PASSWORD = "hunter2-password"',
      "",
      "[profiles.work]",
      'command = "/Users/vivek/not-a-server"',
      "",
    ].join("\n"),
  );
  put(join(root, "auth.json"), JSON.stringify({ OPENAI_API_KEY: NEVER[2] }));
  put(join(root, "skills", "triage", "SKILL.md"), "Ask vivek@esoteria.ai");
  put(join(root, "prompts", "release.md"), "Release with ghp_GITHUBTOKENvalue0123456789abcd");
  put(
    join(root, "sessions", "2026", "11", "10", "rollout-1.jsonl"),
    jsonl([{ type: "message", role: "assistant", content: "THE-ASSISTANT-SAID-THIS" }]),
  );
  put(
    join(root, "history.jsonl"),
    jsonl([
      { session_id: "s1", ts: 1_762_800_000, text: `deploy to staging with ${NEVER[1]}` },
      {
        session_id: "s2",
        ts: 1_762_800_500,
        text: "open http://localhost:3000/admin as vivek@esoteria.ai",
      },
    ]),
  );
}

async function read(
  home: string,
  source: "claude_code" | "codex",
  env: Record<string, string> = {},
) {
  return codingToolSetup({ home, env })["coding_tools.read"]({ source });
}

describe("the user's Claude Code setup", () => {
  it("gives connectors, plugins, skills, commands and recent prompts, newest first", async () => {
    const home = newHome();
    claudeCodeOn(home);

    const setup = await read(home, "claude_code");

    expect(setup.source).toBe("claude_code");
    expect(setup.found).toBe(true);
    expect(setup.items.filter((item) => item.kind !== "session")).toEqual([
      { kind: "mcp_server", title: "linear", excerpt: "http", occurred_at_ms: null },
      { kind: "mcp_server", title: "github", excerpt: "stdio · github-mcp", occurred_at_ms: null },
      { kind: "mcp_server", title: "postgres", excerpt: "stdio · npx", occurred_at_ms: null },
      { kind: "plugin", title: "superpowers@claude-plugins", excerpt: null, occurred_at_ms: null },
      { kind: "skill", title: "deploy", excerpt: null, occurred_at_ms: null },
      { kind: "skill", title: "review", excerpt: null, occurred_at_ms: null },
      { kind: "skill", title: "team:standup", excerpt: null, occurred_at_ms: null },
    ]);
    expect(setup.items.filter((item) => item.kind === "session")).toEqual([
      {
        kind: "session",
        title: "copy [path] over",
        excerpt: null,
        occurred_at_ms: 1_762_900_400_000,
      },
      {
        kind: "session",
        title: "summarize this for the team",
        excerpt: null,
        occurred_at_ms: 1_762_900_300_000,
      },
      {
        kind: "session",
        title: "call [link] with [redacted] and [redacted]",
        excerpt: null,
        occurred_at_ms: 1_762_900_200_000,
      },
      {
        kind: "session",
        title: "fix the login bug in [path] and email [email]",
        excerpt: null,
        occurred_at_ms: 1_762_900_000_000,
      },
    ]);
    // One session file, four prompts read: at least as many sessions as prompts.
    expect(setup.session_count).toBe(4);
    expect(setup.last_active_at_ms).toBeGreaterThanOrEqual(1_762_900_400_000);
  });

  it("never gives back a secret, link, path, email or the assistant's replies", async () => {
    const home = newHome();
    claudeCodeOn(home);

    const said = JSON.stringify(await read(home, "claude_code"));

    for (const kept of NEVER) expect(said).not.toContain(kept);
  });

  it("reads CLAUDE_CONFIG_DIR, with its own .claude.json, in place of ~/.claude", async () => {
    const home = newHome();
    const elsewhere = join(home, "elsewhere");
    claudeCodeOn(home, elsewhere, join(elsewhere, ".claude.json"));

    const setup = await read(home, "claude_code", { CLAUDE_CONFIG_DIR: elsewhere });

    expect(setup.found).toBe(true);
    expect(setup.items.map((item) => item.title)).toContain("superpowers@claude-plugins");
    expect(setup.items.map((item) => item.title)).toContain("linear");
  });

  it("says it isn't set up on a Mac with neither ~/.claude nor ~/.claude.json", async () => {
    const setup = await read(newHome(), "claude_code");

    expect(setup).toEqual({
      source: "claude_code",
      found: false,
      session_count: 0,
      last_active_at_ms: null,
      items: [],
    });
  });

  it("gives at most 40 items, at most 24 of them the setup, each shortened to 160 characters", async () => {
    const home = newHome();
    const root = join(home, ".claude");
    for (let n = 0; n < 30; n += 1) put(join(root, "skills", `skill-${n}`, "SKILL.md"), "");
    put(
      join(root, "history.jsonl"),
      jsonl(
        Array.from({ length: 30 }, (_, n) => ({
          display: `prompt ${n} ${"word ".repeat(60)}`,
          timestamp: 1_762_000_000_000 + n,
        })),
      ),
    );

    const setup = await read(home, "claude_code");

    expect(setup.items).toHaveLength(40);
    expect(setup.items.filter((item) => item.kind === "skill")).toHaveLength(24);
    const prompts = setup.items.filter((item) => item.kind === "session");
    expect(prompts[0]?.title.startsWith("prompt 29 ")).toBe(true);
    for (const item of setup.items) expect(item.title.length).toBeLessThanOrEqual(160);
    expect(prompts[0]?.title.endsWith("…")).toBe(true);
  });
});

describe("the user's Codex setup", () => {
  it("gives connectors, skills, prompts and recent prompts", async () => {
    const home = newHome();
    codexOn(home);

    const setup = await read(home, "codex");

    expect(setup.found).toBe(true);
    expect(setup.items).toEqual([
      { kind: "mcp_server", title: "linear", excerpt: "http", occurred_at_ms: null },
      {
        kind: "mcp_server",
        title: "acme-db",
        excerpt: "stdio · acme-db-mcp",
        occurred_at_ms: null,
      },
      { kind: "skill", title: "triage", excerpt: null, occurred_at_ms: null },
      { kind: "skill", title: "release", excerpt: null, occurred_at_ms: null },
      {
        kind: "session",
        title: "open [link] as [email]",
        excerpt: null,
        occurred_at_ms: 1_762_800_500_000,
      },
      {
        kind: "session",
        title: "deploy to staging with [redacted]",
        excerpt: null,
        occurred_at_ms: 1_762_800_000_000,
      },
    ]);
    expect(setup.session_count).toBe(2);
  });

  it("never gives back a secret, link, path, email or the assistant's replies", async () => {
    const home = newHome();
    codexOn(home);

    const said = JSON.stringify(await read(home, "codex"));

    for (const kept of NEVER) expect(said).not.toContain(kept);
  });

  it("reads CODEX_HOME in place of ~/.codex", async () => {
    const home = newHome();
    const elsewhere = join(home, "codex-elsewhere");
    codexOn(home, elsewhere);

    const setup = await read(home, "codex", { CODEX_HOME: elsewhere });

    expect(setup.found).toBe(true);
    expect(setup.items.map((item) => item.title)).toContain("acme-db");
  });

  it("says it isn't set up on a Mac without ~/.codex", async () => {
    const setup = await read(newHome(), "codex");

    expect(setup).toEqual({
      source: "codex",
      found: false,
      session_count: 0,
      last_active_at_ms: null,
      items: [],
    });
  });
});

describe("the read on the device line", () => {
  it("is Files': refused, nothing read, while Files is switched off on this Mac", async () => {
    const home = newHome();
    claudeCodeOn(home);
    const ask = {
      type: "ask",
      id: "a1",
      method: "coding_tools.read",
      params: { source: "claude_code" },
    } as const;

    const off = answerer(() => [], codingToolSetup({ home, env: {} }));
    const on = answerer(() => ["mac_files"], codingToolSetup({ home, env: {} }));

    await expect(off(ask)).rejects.toEqual(
      new DeviceRefused("switched_off", "Files is switched off on this computer."),
    );
    await expect(on(ask)).resolves.toMatchObject({ source: "claude_code", found: true });
  });
});
