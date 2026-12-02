// The user's Coding tool setup on this Mac (`coding_tools.read`, under Files), read only after the
// user's Allow on its card in chat: Grok Bot's local reader for its FetchConnectedActivity
// (`~/code/grok-re/static/v0793/extracted/dist/local-exec-daemon/main.cjs`), the same files, bound
// and rules. Claude Code's MCP connectors, plugins, skills, commands and recent prompts from
// `~/.claude` and `~/.claude.json` (or `$CLAUDE_CONFIG_DIR`), Codex's from `~/.codex` (or
// `$CODEX_HOME`); names and the user's own prompts only, each shortened (`shortened.ts`), never a
// value from a configuration, a session's contents or the assistant's replies
// (docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md).
import type { Dirent, Stats } from "node:fs";
import { open, readdir, readFile, stat } from "node:fs/promises";
import { basename, join } from "node:path";
import type {
  CodingTool,
  CodingToolsReadResult,
  SetupItem,
  SetupItemKind,
} from "../../contract/generated";
import type { DeviceHandlers } from "../device/asks";
import { namespaced, shortened } from "./shortened";

/** Grok Bot's bound: the most items one read gives, and the most of them the setup may take. */
const MOST_ITEMS = 40;
const MOST_SETUP_ITEMS = 24;
/** Only the end of a history file is read. */
const HISTORY_TAIL_BYTES = 256 * 1024;
/** Session files counted at most, and entries read from one folder at most. */
const MOST_SESSION_FILES = 500;
const MOST_ENTRIES = 200;
/** A prompt that is only a slash command (`/clear`) says nothing of the user's work. */
const SLASH_COMMAND = /^\/[A-Za-z][\w:-]*(?:\s|$)/;
/** Claude Code's stand-ins for what the user pasted. */
const PASTED = /\[(?:Pasted text|Image) #\d+[^\]]*\]/g;

/** `home`: the user's home folder; `env`: this app's environment, which may name the tools'
 * own folders (`CLAUDE_CONFIG_DIR`, `CODEX_HOME`). */
export interface SetupPorts {
  home: string;
  env: Readonly<Record<string, string | undefined>>;
}

export function codingToolSetup(ports: SetupPorts): Pick<DeviceHandlers, "coding_tools.read"> {
  return { "coding_tools.read": ({ source }) => readSetup(source, ports) };
}

/** The setup of `source` on this Mac; `found` false when it isn't set up here. */
export async function readSetup(
  source: CodingTool,
  { home, env }: SetupPorts,
): Promise<CodingToolsReadResult> {
  switch (source) {
    case "claude_code": {
      const named = given(env["CLAUDE_CONFIG_DIR"]);
      return named === undefined
        ? claudeCode(join(home, ".claude"), join(home, ".claude.json"))
        : claudeCode(named, join(named, ".claude.json"));
    }
    case "codex":
      return codex(given(env["CODEX_HOME"]) ?? join(home, ".codex"));
  }
}

async function claudeCode(root: string, configPath: string): Promise<CodingToolsReadResult> {
  if (!(await isFolder(root)) && !(await isFile(configPath))) return notFound("claude_code");
  const config = asObject(await readJson(configPath));
  const projects = Object.values(asObject(config["projects"]));
  const plugins = asObject(
    asObject(await readJson(join(root, "plugins", "installed_plugins.json")))["plugins"],
  );
  const setup = [
    ...mcpServers(config["mcpServers"]),
    ...projects.flatMap((project) => mcpServers(asObject(project)["mcpServers"])),
    ...Object.keys(plugins).map((name) => item("plugin", shortened(name))),
    ...(await skills(join(root, "skills"))),
    ...(await commands(join(root, "commands"), 2)),
  ];
  const sessions = await sessionFiles(join(root, "projects"), 2);
  const prompts = (await historyTail(join(root, "history.jsonl"))).flatMap((row) =>
    typeof row["display"] === "string" ? prompt(row["display"], asTime(row["timestamp"])) : [],
  );
  return found("claude_code", setup, sessions, prompts);
}

async function codex(root: string): Promise<CodingToolsReadResult> {
  if (!(await isFolder(root))) return notFound("codex");
  const setup = [
    ...codexMcpServers(await readText(join(root, "config.toml"))),
    ...(await skills(join(root, "skills"))),
    ...(await commands(join(root, "prompts"), 0)),
  ];
  const sessions = await sessionFiles(join(root, "sessions"), 4);
  const prompts = (await historyTail(join(root, "history.jsonl"))).flatMap((row) => {
    const seconds = asTime(row["ts"]);
    // Codex writes seconds; a time already in milliseconds is kept.
    const ms = seconds === null ? null : seconds < 1e12 ? seconds * 1000 : seconds;
    return typeof row["text"] === "string" ? prompt(row["text"], ms) : [];
  });
  return found("codex", setup, sessions, prompts);
}

function notFound(source: CodingTool): CodingToolsReadResult {
  return { source, found: false, session_count: 0, last_active_at_ms: null, items: [] };
}

/** The setup first (at most 24), then the newest prompts up to 40 in all. */
function found(
  source: CodingTool,
  setup: SetupItem[],
  sessions: { count: number; lastActiveMs: number | null },
  prompts: SetupItem[],
): CodingToolsReadResult {
  const kept = distinct(setup).slice(0, MOST_SETUP_ITEMS);
  const recent = distinct(prompts)
    .sort((a, b) => (b.occurred_at_ms ?? 0) - (a.occurred_at_ms ?? 0))
    .slice(0, MOST_ITEMS - kept.length);
  return {
    source,
    found: true,
    session_count: Math.max(sessions.count, recent.length),
    last_active_at_ms: latest(sessions.lastActiveMs, recent[0]?.occurred_at_ms ?? null),
    items: [...kept, ...recent],
  };
}

function item(kind: SetupItemKind, title: string, excerpt: string | null = null): SetupItem {
  return { kind, title, excerpt, occurred_at_ms: null };
}

function prompt(text: string, at: number | null): SetupItem[] {
  const said = text.replace(PASTED, " ").trim();
  if (said.length === 0 || SLASH_COMMAND.test(said)) return [];
  return [{ kind: "session", title: shortened(said), excerpt: null, occurred_at_ms: at }];
}

function distinct(items: SetupItem[]): SetupItem[] {
  const seen = new Set<string>();
  return items.filter((each) => {
    const key = `${each.kind}\n${each.title}`;
    if (each.title.length === 0 || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Claude Code's MCP connectors: each by name, with how it is reached, never its command's
 * folder, arguments, address or settings. */
function mcpServers(servers: unknown): SetupItem[] {
  return Object.entries(asObject(servers)).map(([name, server]) => {
    const { command, url, type } = asObject(server);
    if (typeof command === "string" && command.length > 0) {
      return item("mcp_server", shortened(name), stdio(command));
    }
    const kind = typeof type === "string" && type.length > 0 ? type : undefined;
    const reached =
      typeof url === "string" && url.length > 0 ? (kind ?? "http") : (kind ?? "unknown");
    return item("mcp_server", shortened(name), shortened(reached));
  });
}

function stdio(command: string): string {
  return shortened(`stdio · ${basename(command)}`);
}

const TOML_SERVER = /^\s*\[\s*mcp_servers\.(?:"([^"]+)"|([A-Za-z0-9_-]+))\s*(\.[^\]]*)?\]\s*$/;
const TOML_TABLE = /^\s*\[/;
const TOML_COMMAND = /^\s*command\s*=\s*"([^"]*)"/;
const TOML_URL = /^\s*url\s*=\s*"/;

/** Codex's MCP connectors from its config.toml, read line by line: a server's own table names it
 * and its command or url says how it is reached; its sub-tables (`.env`) and every other table
 * are passed over. */
function codexMcpServers(toml: string | undefined): SetupItem[] {
  if (toml === undefined) return [];
  const reached = new Map<string, string>();
  let inServer: string | undefined;
  for (const line of toml.split(/\r?\n/)) {
    const table = TOML_SERVER.exec(line);
    if (table !== null) {
      const name = table[1] ?? table[2] ?? "";
      if (!reached.has(name)) reached.set(name, "unknown");
      inServer = table[3] === undefined ? name : undefined;
      continue;
    }
    if (TOML_TABLE.test(line)) {
      inServer = undefined;
      continue;
    }
    if (inServer === undefined) continue;
    const command = TOML_COMMAND.exec(line);
    if (command !== null) reached.set(inServer, stdio(command[1] ?? ""));
    else if (TOML_URL.test(line)) reached.set(inServer, "http");
  }
  return [...reached].map(([name, how]) => item("mcp_server", shortened(name), how));
}

/** A skills folder: each folder in it holding a SKILL.md, by its name. */
async function skills(folder: string): Promise<SetupItem[]> {
  const named: SetupItem[] = [];
  for (const entry of await entries(folder)) {
    const path = join(folder, entry.name);
    if ((await isFolderEntry(path, entry)) && (await isFile(join(path, "SKILL.md")))) {
      named.push(item("skill", shortened(entry.name)));
    }
  }
  return named;
}

/** A commands (or prompts) folder: each .md file by its name, with the folders it sits in
 * `depth` deep as its namespace ("team:standup"). */
async function commands(
  folder: string,
  depth: number,
  namespace: string[] = [],
): Promise<SetupItem[]> {
  const named: SetupItem[] = [];
  for (const entry of await entries(folder)) {
    const path = join(folder, entry.name);
    if (entry.name.endsWith(".md") && (await isFileEntry(path, entry))) {
      named.push(item("skill", namespaced([...namespace, entry.name.slice(0, -3)])));
    } else if (depth > 0 && (await isFolderEntry(path, entry))) {
      named.push(...(await commands(path, depth - 1, [...namespace, entry.name])));
    }
  }
  return named;
}

/** How many sessions the tool kept (its .jsonl files up to `depth` folders down, at most 500,
 * newest folders first) and when the newest changed; never what they hold. */
async function sessionFiles(
  folder: string,
  depth: number,
): Promise<{ count: number; lastActiveMs: number | null }> {
  let count = 0;
  let lastActiveMs: number | null = null;
  const walk = async (at: string, level: number): Promise<void> => {
    for (const entry of await entries(at, "newest")) {
      if (count >= MOST_SESSION_FILES) return;
      const path = join(at, entry.name);
      if (entry.isDirectory()) {
        if (level < depth) await walk(path, level + 1);
      } else if (entry.isFile() && entry.name.endsWith(".jsonl")) {
        count += 1;
        const changed = await statOf(path);
        if (changed) lastActiveMs = latest(lastActiveMs, Math.floor(changed.mtimeMs));
      }
    }
  };
  await walk(folder, 0);
  return { count, lastActiveMs };
}

/** The rows of the last 256 KB of a JSON-lines file; a row cut by the start, or not an object,
 * is left out. */
async function historyTail(path: string): Promise<Record<string, unknown>[]> {
  let file;
  try {
    file = await open(path, "r");
  } catch {
    return [];
  }
  try {
    const { size } = await file.stat();
    const length = Math.min(size, HISTORY_TAIL_BYTES);
    const bytes = Buffer.alloc(length);
    await file.read(bytes, 0, length, size - length);
    const lines = bytes.toString("utf8").split("\n");
    if (length < size) lines.shift();
    return lines.flatMap((line) => {
      const row = parsed(line);
      return row === undefined ? [] : [row];
    });
  } finally {
    await file.close();
  }
}

function parsed(text: string): Record<string, unknown> | undefined {
  try {
    const value: unknown = JSON.parse(text);
    return isObject(value) ? value : undefined;
  } catch {
    return undefined;
  }
}

async function readText(path: string): Promise<string | undefined> {
  try {
    return await readFile(path, "utf8");
  } catch {
    return undefined;
  }
}

async function readJson(path: string): Promise<unknown> {
  const text = await readText(path);
  return text === undefined ? undefined : parsed(text);
}

/** A folder's entries by name (newest name first for sessions), at most 200; none when it can't
 * be read. */
async function entries(folder: string, order: "name" | "newest" = "name"): Promise<Dirent[]> {
  let listed: Dirent[];
  try {
    listed = await readdir(folder, { withFileTypes: true });
  } catch {
    return [];
  }
  const direction = order === "name" ? 1 : -1;
  return listed
    .sort((a, b) => direction * (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
    .slice(0, MOST_ENTRIES);
}

async function statOf(path: string): Promise<Stats | undefined> {
  try {
    return await stat(path);
  } catch {
    return undefined;
  }
}

async function isFolder(path: string): Promise<boolean> {
  return (await statOf(path))?.isDirectory() ?? false;
}

async function isFile(path: string): Promise<boolean> {
  return (await statOf(path))?.isFile() ?? false;
}

async function isFolderEntry(path: string, entry: Dirent): Promise<boolean> {
  return entry.isDirectory() || (entry.isSymbolicLink() && (await isFolder(path)));
}

async function isFileEntry(path: string, entry: Dirent): Promise<boolean> {
  return entry.isFile() || (entry.isSymbolicLink() && (await isFile(path)));
}

function given(value: string | undefined): string | undefined {
  return value === undefined || value.trim().length === 0 ? undefined : value;
}

function asTime(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value >= 0
    ? Math.floor(value)
    : null;
}

function latest(a: number | null, b: number | null): number | null {
  if (a === null) return b;
  if (b === null) return a;
  return Math.max(a, b);
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asObject(value: unknown): Record<string, unknown> {
  return isObject(value) ? value : {};
}
