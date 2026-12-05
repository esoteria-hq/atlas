// Atlas's coding agent on this Mac: OpenCode 2's server (`opencode serve`, its `/api` routes and its
// event stream as 2.2.7 serves them), one per job on loopback, driven as the cloud computer drives
// its own (cloud_computer/cloud_computer/opencode.py, ported). Its sessions run the primary agent
// `atlas` its configuration defines, whose system text is Atlas's (the job's brief), so OpenCode's
// own prompt never reaches the model. Its one provider is the engine's model relay through the
// app's forwarder (`relay.ts`), on the API the relay takes the job's calls on (the Responses API,
// or the Messages API on the user's own Anthropic or OpenRouter key), keyed by the forwarder's key
// from its environment, so the job's
// own relay token never enters its box; it runs unattended (what would ask a person is refused), with no
// web search, sharing or updating itself, none of its built-in skills that work outside the job, and
// its own state in the job's folder. Its basic auth
// (user `opencode`) takes a password made for each start, so nothing else on the Mac drives it.
import type { CodingRelay, CodingWire } from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { quoted } from "./programs";

const PROVIDER = "atlas";
const MODEL = "coding";
/** The agent a job's session runs, and what its system text starts with before the job's brief. */
export const AGENT = "atlas";
const IDENTITY = "You are Atlas's coding agent.";
/** OpenCode's built-in subagents, which the `atlas` agent may hand part of its work to, each told
 * who it works for in place of OpenCode's own prompt (their descriptions stay OpenCode's). */
const SUBAGENTS: Record<string, string> = {
  general:
    "You are a helper of Atlas's coding agent, working in the job's repository. Do the task you are given, then say plainly what you did or found.",
  explore:
    "You are a helper of Atlas's coding agent, working in the job's repository. Find the files and code the task asks about, as thoroughly as it says, without changing anything, then say plainly what you found and where.",
};
const TOKEN_VARIABLE = "CODING_JOB_TOKEN";
const PASSWORD_VARIABLE = "OPENCODE_SERVER_PASSWORD";
/** OpenCode's rules, the last that matches winning: everything allowed, reading and listing
 * outside the repository too (`external_directory`), which the job's box guards as it does the
 * shell's, then a question refused, since nobody answers a coding job, and a .env file's read. */
const PERMISSIONS = [
  { action: "*", resource: "*", effect: "allow" },
  { action: "question", resource: "*", effect: "deny" },
  { action: "doom_loop", resource: "*", effect: "deny" },
  { action: "read", resource: "*.env", effect: "deny" },
  { action: "read", resource: "*.env.*", effect: "deny" },
  { action: "read", resource: "*.env.example", effect: "allow" },
];
/** OpenCode's built-in skills that work outside the job, turned off by its policies: `report` files
 * an issue on OpenCode's GitHub with `gh`, `opencode` is about setting OpenCode itself up, and
 * `browser` drives the in-app browser of OpenCode's desktop app, which a job doesn't have. Atlas's
 * coding skills and the repository's own stay. */
export const BUILT_IN_SKILLS_OFF = ["report", "opencode", "browser"];
const ASK_MS = 30_000;
const PAGE = 200;
const TURN_ENDS = new Set(
  ["succeeded", "failed", "interrupted"].map((outcome) => `session.execution.${outcome}`),
);

/** How a session's turn (OpenCode's execution) settled. */
export type Settled = "succeeded" | "failed" | "interrupted";
/** How a reply reaches a running turn: at its next step (steer) or after its reply (queue). */
export type Delivery = "steer" | "queue";
/** What waiting on a session brings: how its turn settled, a step of its that ended, or nothing
 * within the time waited. */
export type News = Settled | "stepped" | null;
/** A file a prompt hands OpenCode: an image it reads from its file:// URI and shows the model. */
export interface PromptFile {
  uri: string;
  name: string;
}

/** The `atlas` agent's system text: who it is, then the job's brief. */
export function system(brief: string): string {
  return brief ? `${IDENTITY}\n\n${brief}` : IDENTITY;
}

/** The AI SDK provider OpenCode speaks to the relay with, by the API the relay takes the job's
 * calls on: the Responses API, or, on the user's own Anthropic or OpenRouter key, the Messages API,
 * which keys a call with `x-api-key`. */
const PACKAGES: Record<CodingWire, string> = {
  responses: "aisdk:@ai-sdk/openai",
  messages: "aisdk:@ai-sdk/anthropic",
};

/** OpenCode's configuration for one job: the relay as its one provider on the relay's wire, the
 * `atlas` agent as its default (its subagents told who they work for too, so none of OpenCode's own
 * prompts reaches the model), and the coding skills in the job's folder. */
export function openCodeConfig(
  relay: CodingRelay,
  brief: string,
  skills: string | null,
): Record<string, unknown> {
  return {
    $schema: "https://opencode.ai/config.json",
    model: `${PROVIDER}/${MODEL}`,
    default_agent: AGENT,
    update: "disable",
    share: "disabled",
    websearch: false,
    skills: skills ? [`${skills}/skills`] : [],
    permissions: PERMISSIONS,
    policies: BUILT_IN_SKILLS_OFF.map((skill) => ({
      action: "skill.use",
      resource: skill,
      effect: "deny",
    })),
    providers: {
      [PROVIDER]: {
        package: PACKAGES[relay.wire ?? "responses"],
        name: "Atlas",
        settings: { baseURL: relay.base_url, apiKey: `{env:${TOKEN_VARIABLE}}` },
        models: {
          [MODEL]: {
            name: "Atlas's model",
            capabilities: { tools: true, input: ["text", "image"], output: ["text"] },
            limit: { context: 128_000, output: 32_000 },
          },
        },
      },
    },
    agents: {
      [AGENT]: { mode: "primary", description: IDENTITY, system: system(brief) },
      ...Object.fromEntries(
        Object.entries(SUBAGENTS).map(([name, told]) => [name, { system: told }]),
      ),
    },
  };
}

export interface ServeSpec {
  binary: string;
  repository: string;
  /** Where OpenCode keeps its own state, caches and the provider package it fetches. */
  state: string;
  /** What it writes is added to this file. */
  log: string;
  port: number;
  relay: CodingRelay;
  password: string;
  brief: string;
  /** Atlas's coding skills in the job's folder (`skills/<name>/SKILL.md`); none when the app
   * carries none. */
  skills: string | null;
}

/** The shell command line that serves OpenCode for the job until it is stopped, and what is added
 * to its environment: the relay token and the server's password go only there, never on the
 * command line, which any process can list. */
export function serve(spec: ServeSpec): { command: string; env: Record<string, string> } {
  const config = JSON.stringify(openCodeConfig(spec.relay, spec.brief, spec.skills));
  const state = ["DATA", "CONFIG", "CACHE", "STATE"]
    .map((kind) => `XDG_${kind}_HOME=${quoted(`${spec.state}/${kind.toLowerCase()}`)}`)
    .join(" ");
  const command =
    `cd ${quoted(spec.repository)} && OPENCODE_CONFIG_CONTENT=${quoted(config)} ${state}` +
    ` npm_config_cache=${quoted(`${spec.state}/npm`)}` +
    ` exec ${quoted(spec.binary)} serve --hostname 127.0.0.1 --port ${spec.port}` +
    ` </dev/null >>${quoted(spec.log)} 2>&1`;
  return {
    command,
    env: { [TOKEN_VARIABLE]: spec.relay.token, [PASSWORD_VARIABLE]: spec.password },
  };
}

/** The server didn't answer, or answered with an error. */
export class OpenCodeDown extends Error {}

/** One running OpenCode server, by its port and password, working in the job's repository. */
export class OpenCodeServer {
  private readonly base: string;
  private readonly authorization: string;

  constructor(
    port: number,
    password: string,
    private readonly directory: string,
  ) {
    this.base = `http://127.0.0.1:${port}`;
    this.authorization = `Basic ${Buffer.from(`opencode:${password}`).toString("base64")}`;
  }

  async answering(): Promise<boolean> {
    try {
      await this.ask("GET", "/api/session/active");
      return true;
    } catch {
      return false;
    }
  }

  /** A session of the `atlas` agent in the repository. */
  async newSession(title: string): Promise<string> {
    const body = { title, agent: AGENT, location: { directory: this.directory } };
    const made = await this.ask("POST", "/api/session", body);
    const id = isRecord(made) && isRecord(made["data"]) ? made["data"]["id"] : undefined;
    if (typeof id !== "string") throw new OpenCodeDown("OpenCode made no session.");
    return id;
  }

  /** Tell the session `text` with `files`. An idle session starts a turn with it at once; a
   * running one takes it at its next step (`steer`) or after its current reply (`queue`). */
  async prompt(
    session: string,
    text: string,
    files: PromptFile[] = [],
    delivery: Delivery = "steer",
  ): Promise<void> {
    const body = { text, delivery, ...(files.length ? { files } : {}) };
    await this.ask("POST", `/api/session/${session}/prompt`, body);
  }

  /** Stop the session's running turn now; its step in flight ends aborted. */
  async interrupt(session: string): Promise<void> {
    await this.ask("POST", `/api/session/${session}/interrupt`);
  }

  /** How the session's last turn ended once it is idle with nothing waiting; null while a turn
   * runs or a message waits to start one. */
  async settled(session: string): Promise<Settled | null> {
    const active = dataOf(await this.ask("GET", "/api/session/active"));
    if (isRecord(active) && session in active) return null;
    const waiting = dataOf(await this.ask("GET", `/api/session/${session}/inbox`));
    if (Array.isArray(waiting) && waiting.length > 0) return null;
    const found = dataOf(await this.ask("GET", `/api/session/${session}`));
    const outcome = isRecord(found) ? found["outcome"] : undefined;
    return outcome === "succeeded" || outcome === "failed" || outcome === "interrupted"
      ? outcome
      : null;
  }

  /** Waits on the server's event stream for the session's next news: how its turn settled
   * (checked again on each turn's end, so a reply that started the next turn is no end),
   * "stepped" when a step of its ended, or null after `quietMs` of neither. OpenCodeDown when the
   * stream can't be read. */
  async news(session: string, quietMs: number): Promise<News> {
    const deadline = Date.now() + quietMs;
    const stream = new AbortController();
    try {
      let answer: Response;
      try {
        answer = await fetch(`${this.base}/api/event`, {
          headers: { authorization: this.authorization, accept: "text/event-stream" },
          signal: stream.signal,
        });
      } catch (error) {
        throw new OpenCodeDown(`OpenCode's event stream broke: ${String(error)}`);
      }
      if (!answer.ok || !answer.body) {
        throw new OpenCodeDown(`OpenCode answered ${answer.status} to its event stream.`);
      }
      const settled = await this.settled(session);
      if (settled !== null) return settled;
      const reader = answer.body.getReader();
      const decoder = new TextDecoder();
      let buffered = "";
      for (;;) {
        const left = deadline - Date.now();
        if (left <= 0) return null;
        const read = await readWithin(reader, left).catch((error: unknown) => {
          throw new OpenCodeDown(`OpenCode's event stream broke: ${String(error)}`);
        });
        if (read === null) return null;
        if (read.done) throw new OpenCodeDown("OpenCode's event stream ended.");
        buffered += decoder.decode(read.value, { stream: true });
        for (let end = buffered.indexOf("\n"); end >= 0; end = buffered.indexOf("\n")) {
          const kind = eventOf(buffered.slice(0, end), session);
          buffered = buffered.slice(end + 1);
          if (kind === "session.step.ended") return "stepped";
          if (kind !== null && TURN_ENDS.has(kind)) {
            const outcome = await this.settled(session);
            if (outcome !== null) return outcome;
          }
        }
      }
    } finally {
      stream.abort();
    }
  }

  /** The session's messages as OpenCode keeps them, oldest first. */
  async messages(session: string): Promise<Record<string, unknown>[]> {
    const found: Record<string, unknown>[] = [];
    let cursor = "";
    for (;;) {
      // The first page sets the order; a cursor carries it on, and 2.2.7 refuses both.
      const place = cursor ? `cursor=${encodeURIComponent(cursor)}` : "order=asc";
      const page = await this.ask("GET", `/api/session/${session}/message?${place}&limit=${PAGE}`);
      const data = dataOf(page);
      const messages = Array.isArray(data) ? data.filter(isRecord) : [];
      found.push(...messages);
      const next = isRecord(page) && isRecord(page["cursor"]) ? page["cursor"]["next"] : null;
      if (messages.length < PAGE || typeof next !== "string" || !next) return found;
      cursor = next;
    }
  }

  private async ask(method: string, path: string, body?: unknown): Promise<unknown> {
    let answer: Response;
    try {
      answer = await fetch(this.base + path, {
        method,
        headers: { authorization: this.authorization, "content-type": "application/json" },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
        signal: AbortSignal.timeout(ASK_MS),
      });
    } catch (error) {
      throw new OpenCodeDown(`OpenCode didn't answer ${path}: ${String(error)}`);
    }
    const text = await answer.text().catch(() => "");
    if (!answer.ok) throw new OpenCodeDown(`OpenCode answered ${answer.status} to ${path}.`);
    return text ? readJson(text) : null;
  }
}

/** The coding agent's last words in the session: its summary of the turn. */
export function lastWords(messages: Record<string, unknown>[]): string {
  for (const message of [...messages].reverse()) {
    if (message["type"] !== "assistant" || !Array.isArray(message["content"])) continue;
    const texts = message["content"]
      .filter(isRecord)
      .filter((part) => part["type"] === "text")
      .map((part) => String(part["text"] ?? ""))
      .filter(Boolean);
    if (texts.length) return texts.join("\n");
  }
  return "";
}

/** Why OpenCode said the turn failed: the last error its messages carry. */
export function failure(messages: Record<string, unknown>[]): string {
  for (const message of [...messages].reverse()) {
    const error = message["error"];
    if (isRecord(error)) return String(error["message"] ?? error["type"] ?? "");
  }
  return "Atlas's coding agent failed without saying why.";
}

function dataOf(answer: unknown): unknown {
  return isRecord(answer) ? answer["data"] : undefined;
}

/** The type of the event a `data:` line of the stream carries when it is about `session`. */
function eventOf(line: string, session: string): string | null {
  if (!line.startsWith("data:")) return null;
  const event = readJson(line.slice(5));
  if (!isRecord(event) || !isRecord(event["data"])) return null;
  if (event["data"]["sessionID"] !== session) return null;
  return typeof event["type"] === "string" ? event["type"] : null;
}

/** The stream's next chunk, or null when none came within `ms`. */
async function readWithin(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  ms: number,
): Promise<Awaited<ReturnType<typeof reader.read>> | null> {
  let timer: NodeJS.Timeout | undefined;
  const late = new Promise<null>((resolve) => {
    timer = setTimeout(() => resolve(null), ms);
  });
  try {
    return await Promise.race([reader.read(), late]);
  } finally {
    clearTimeout(timer);
  }
}
