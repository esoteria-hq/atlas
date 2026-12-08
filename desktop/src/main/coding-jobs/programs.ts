// How the user's own coding agents run a coding job on this Mac, one live session each, ported from
// the cloud computer's drivers (cloud_computer/cloud_computer/claude_code.py and codex.py)
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
import type {
  CodingHarnessSpec,
  CodingToolStep,
  CodingTranscriptEntry,
  MacCodingAgent,
  MacCodingTrouble,
} from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { boxShellOf } from "../mac-commands/shell";
import { acpProgram } from "./acp-program";
import { piProgram } from "./pi-program";
import { asEntries, type Said, said as message, step, target } from "./transcript";
import { COMPUTER } from "../computer-word";

export type Line = Record<string, unknown>;

/** A job's process, as its command line is built. Paths are real paths on this Mac. */
export interface SessionSpec {
  binary: string;
  repository: string;
  /** The JSON lines it prints are added to this file, anything else to `log`. */
  output: string;
  log: string;
  /** Its session (Claude Code's, named before the first turn) or thread to take up again. */
  session: string | null;
  resume: boolean;
  brief: string;
  /** Atlas's coding skills in the job's folder, as a plugin (`skills/<name>/SKILL.md`); none when
   * the app carries none. */
  skills: string | null;
  /** The model the user named; none leaves it the coding agent's own. */
  model: string | null;
  /** The ACP harness specification when `agent === "acp"`. */
  harness?: CodingHarnessSpec | null;
}

/** The job's process as it is run: its shell command line, which anyone listing processes can
 * read, and what is added to its environment, which they can't. */
export interface Turn {
  command: string;
  env: Record<string, string>;
}

/** An image a message shows the coding agent: where it is in the repository, its type and its
 * bytes (base64). */
export interface Shown {
  path: string;
  mediaType: string;
  data: string;
}

export interface Outcome {
  state: "done" | "failed" | "stopped";
  error: string | null;
  trouble: MacCodingTrouble | null;
  session: string | null;
  /** Its last words to the user: its summary of the turn. */
  summary: string;
}

export interface Program {
  name: string;
  command: string;
  /** A new session's id, for one that is named before its first turn. */
  newSession(): string | null;
  /** The job's process: its shell command line (sh), reading what it is told on its standard
   * input, and the environment it adds. */
  process(spec: SessionSpec): Turn;
  /** The lines the process is told first, before any message, once what it said (`said`) lets
   * them be told; null until then. */
  opening(spec: SessionSpec, said: Line[]): Line[] | null;
  /** The lines telling it `text` and `shown` now, the process having said `said`: a new turn when
   * it is idle, else a steer into the running one. `number` names this telling among the
   * process's. Null while it can't be told yet. */
  tell(said: Line[], number: number, text: string, shown: Shown[]): Line[] | null;
  /** The lines that stop its running turn, keeping its session; none when no turn runs. */
  interrupt(said: Line[], number: number): Line[];
  /** Its own requests not yet `answered`, each with the line answering it: the job runs it
   * without asking, so whatever it asks is refused and it carries on. */
  answers(said: Line[], answered: ReadonlySet<string>): [string, Line][];
  /** Whether every one of the `told` tellings was taken and no turn runs. */
  idle(said: Line[], told: number): boolean;
  /** How its last turn went, from what the process said; `stopped` when Atlas ended it. */
  outcome(said: Line[], stopped: boolean): Outcome;
  /** Whether a turn still running was already refused (its key or sign-in), so it can end now
   * rather than after the coding agent's own retries. */
  refused(said: Line[]): MacCodingTrouble | null;
  /** What the process said as the job's messages and steps, oldest first: each message it was
   * told as it took it, and what it said and ran (`transcript.ts`). */
  entries(said: Line[]): CodingTranscriptEntry[];
}

/** The line a process's command line writes before the coding agent's own when its program is
 * gone, as the cloud computer's drivers write it (cloud_computer/cloud_computer/own_agents.py). */
const NOT_INSTALLED = { type: "atlas", subtype: "not_installed" };

function installedOrMark(spec: SessionSpec): string {
  const marker = quoted(JSON.stringify(NOT_INSTALLED));
  return `[ -x ${quoted(spec.binary)} ] || { echo ${marker} >>${quoted(spec.output)}; exit 3; }; `;
}

function marked(said: Line[], line: Line): boolean {
  return said.some((event) => Object.entries(line).every(([key, value]) => event[key] === value));
}

function notInstalled(name: string): Outcome {
  return ended("failed", `${name} isn't installed on this ${COMPUTER}.`, "not_installed", null);
}

export function quoted(word: string): string {
  return `'${word.replace(/'/g, `'\\''`)}'`;
}

export function jsonLines(text: string): Line[] {
  return text
    .split("\n")
    .map((line) => readJson(line))
    .filter(isRecord);
}

export function claudeFlags(spec: SessionSpec): string[] {
  return [
    "-p",
    "--input-format",
    "stream-json",
    "--output-format",
    "stream-json",
    "--verbose",
    "--replay-user-messages",
    "--dangerously-skip-permissions",
    spec.resume ? "--resume" : "--session-id",
    spec.session ?? "",
    ...(spec.brief ? ["--append-system-prompt", spec.brief] : []),
    ...(spec.model ? ["--model", spec.model] : []),
    ...(spec.skills ? ["--plugin-dir", spec.skills] : []),
  ];
}

/** How Claude Code ends a turn its interrupt stopped. */
const INTERRUPTED = "error_during_execution";

function echoed(event: Line): boolean {
  return event["type"] === "user" && event["isReplay"] === true;
}

const claudeCode: Program = {
  name: "Claude Code",
  command: "claude",
  newSession: () => crypto.randomUUID(),
  process: (spec) => {
    const command =
      installedOrMark(spec) +
      `cd ${quoted(spec.repository)} && DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` +
      ` exec ${quoted(spec.binary)} ${claudeFlags(spec).map(quoted).join(" ")}` +
      ` >>${quoted(spec.output)} 2>>${quoted(spec.log)}`;
    return { command, env: {} };
  },
  opening: () => [],
  tell: (_said, _number, text, shown) => [
    {
      type: "user",
      message: {
        role: "user",
        content: [
          ...shown.map((each) => ({
            type: "image",
            source: { type: "base64", media_type: each.mediaType, data: each.data },
          })),
          { type: "text", text },
        ],
      },
      parent_tool_use_id: null,
    },
  ],
  interrupt: (_said, number) => [
    {
      type: "control_request",
      request_id: `interrupt-${number}`,
      request: { subtype: "interrupt" },
    },
  ],
  answers: () => [],
  // Every message told was taken (Claude Code echoes each as it takes it), and a result came
  // after the last.
  idle: (said, told) => {
    let echoes = 0;
    let lastEcho = -1;
    let lastResult = -1;
    said.forEach((event, at) => {
      if (echoed(event)) {
        echoes += 1;
        lastEcho = at;
      } else if (event["type"] === "result") lastResult = at;
    });
    return echoes >= told && (told === 0 || lastResult > lastEcho);
  },
  outcome: (said, stopped) => {
    const session = firstString(said, "session_id");
    const result = [...said].reverse().find((event) => event["type"] === "result");
    if (marked(said, NOT_INSTALLED)) return notInstalled("Claude Code");
    if (!result) {
      if (claudeKeyRefused(said))
        return ended("failed", "Anthropic refused the Claude API key.", "bad_key", session);
      if (stopped) return ended("stopped", null, null, session);
      return ended("failed", "Claude Code stopped without saying how it ended.", null, session);
    }
    const text = String(result["result"] ?? result["subtype"] ?? "");
    if (result["is_error"] !== true)
      return { ...ended("done", null, null, session), summary: text };
    if (result["subtype"] === INTERRUPTED) return ended("stopped", null, null, session);
    const words = text || "Claude Code failed.";
    if (text.includes("/login") || text.includes("Not logged in"))
      return ended("failed", words, "not_signed_in", session);
    const keyRefused =
      claudeKeyRefused(said) ||
      result["api_error_status"] === UNAUTHORIZED ||
      text.includes("API key");
    return ended("failed", words, keyRefused ? "bad_key" : null, session);
  },
  refused: (said) => (claudeKeyRefused(said) ? "bad_key" : null),
  entries: (said) => claudeEntries(said),
};

/** The model Claude Code names on a message it made up itself (an API error's), not the model's. */
const SYNTHETIC = "<synthetic>";

function claudeEntries(said: Line[]): CodingTranscriptEntry[] {
  const kept: Said[] = [];
  const tools = new Map<string, CodingToolStep>();
  let lastId: unknown = null;
  for (const event of said) {
    const told = isRecord(event["message"]) ? event["message"] : {};
    if (echoed(event)) {
      const content = told["content"];
      kept.push(message("user", typeof content === "string" ? content : textOf(blocks(told))));
      lastId = null;
    } else if (event["type"] === "assistant") {
      if (told["model"] === SYNTHETIC) continue;
      const reply = message("assistant");
      for (const block of blocks(told)) {
        if (block["type"] === "text") reply.texts.push(String(block["text"] ?? ""));
        if (block["type"] !== "tool_use") continue;
        const given = isRecord(block["input"]) ? block["input"] : {};
        const used = step(String(block["name"] ?? ""), "running", target(given));
        tools.set(String(block["id"]), used);
        reply.tools.push(used);
      }
      const last = kept.at(-1);
      const id = told["id"] ?? null;
      if (id !== null && id === lastId && last) {
        last.texts.push(...reply.texts);
        last.tools.push(...reply.tools);
      } else {
        kept.push(reply);
        lastId = id;
      }
    } else if (event["type"] === "user") {
      for (const block of blocks(told)) {
        const used = tools.get(String(block["tool_use_id"]));
        if (block["type"] === "tool_result" && used) {
          used.status = block["is_error"] ? "error" : "completed";
          const content = block["content"];
          const raw = typeof content === "string" ? content : textOf(blocks(block));
          if (raw.trim()) used.output = raw.trim().slice(0, 4_000);
        }
      }
    } else if (event["type"] === "result" && event["subtype"] !== INTERRUPTED) {
      const text = String(event["result"] ?? "");
      if (event["is_error"]) kept.push(message("assistant"));
      else if (text && finalText(kept) !== text) kept.push(message("assistant", text));
      lastId = null;
    }
  }
  return asEntries(kept);
}

function blocks(told: Line): Line[] {
  const content = told["content"];
  return Array.isArray(content) ? content.filter(isRecord) : [];
}

function textOf(given: Line[]): string {
  return given
    .filter((block) => block["type"] === "text")
    .map((block) => String(block["text"] ?? ""))
    .join("\n");
}

function finalText(kept: Said[]): string | null {
  const last = kept.at(-1);
  if (!last || last.role !== "assistant") return null;
  return last.texts.join("\n").trim() || null;
}

/** What Anthropic answering 401 looks like in Claude Code's lines: it retries a refused key for
 * minutes before it ends, so its first retry says so. */
const UNAUTHORIZED = 401;

function claudeKeyRefused(said: Line[]): boolean {
  return said.some(
    (event) =>
      (event["type"] === "system" && event["error_status"] === UNAUTHORIZED) ||
      (event["type"] === "assistant" && event["api_error_status"] === UNAUTHORIZED),
  );
}

const THREAD = "thread";
const LOGIN = "login";
const TURN = "turn-";
const SIGNED_IN = "signed_in";
const BY_SIGN_IN = { type: "atlas", subtype: SIGNED_IN, by: "sign_in" };
const BY_KEY = { type: "atlas", subtype: SIGNED_IN, by: "key" };
const NOT_ASKED =
  "Atlas runs you without asking: decide yourself, or end your turn with your question for the" +
  " user in your last message.";
/** The handshake Codex's app server takes before any request. */
const HANDSHAKE: Line[] = [
  {
    id: "initialize",
    method: "initialize",
    params: { clientInfo: { name: "atlas", title: "Atlas", version: "1" }, capabilities: null },
  },
  { method: "initialized" },
];

const codex: Program = {
  name: "Codex",
  command: "codex",
  newSession: () => null,
  process: (spec) => {
    const command =
      installedOrMark(spec) +
      `cd ${quoted(spec.repository)} && exec ${launcher(codexLaunch(spec))}`;
    return { command, env: {} };
  },
  // Codex's own approvals and sandbox are off, as the job's box is the guard; a thread asked for
  // while Codex still signs in by key fails, so it waits for that sign-in.
  opening: (spec, said) => {
    if (!marked(said, BY_SIGN_IN) && !marked(said, BY_KEY)) return null;
    const signedIn = said.some((event) => event["method"] === "account/login/completed");
    if (marked(said, BY_KEY) && (!signedIn || codexKeyRefused(said) !== null)) return null;
    const params = {
      cwd: spec.repository,
      approvalPolicy: "never",
      sandbox: "danger-full-access",
      ...(spec.brief ? { developerInstructions: spec.brief } : {}),
      ...(spec.model ? { model: spec.model } : {}),
    };
    const thread =
      spec.resume && spec.session
        ? { id: THREAD, method: "thread/resume", params: { ...params, threadId: spec.session } }
        : { id: THREAD, method: "thread/start", params };
    return [thread];
  },
  tell: (said, number, text, shown) => {
    const thread = codexThread(said);
    if (thread === null) return null;
    const input = [
      ...shown.map((each) => ({ type: "localImage", path: each.path })),
      { type: "text", text, text_elements: [] },
    ];
    return [{ id: `${TURN}${number}`, method: "turn/start", params: { threadId: thread, input } }];
  },
  interrupt: (said, number) => {
    const thread = codexThread(said);
    const running = codexRunning(said);
    if (thread === null || running === null) return [];
    return [
      {
        id: `interrupt-${number}`,
        method: "turn/interrupt",
        params: { threadId: thread, turnId: running },
      },
    ];
  },
  answers: (said, answered) =>
    said
      .filter((event) => "id" in event && "method" in event && !answered.has(String(event["id"])))
      .map((event) => [
        String(event["id"]),
        { id: event["id"], error: { code: -32000, message: NOT_ASKED } },
      ]),
  idle: (said, told) => {
    if (codexAnswer(said, THREAD) === null) return false;
    if (codexThread(said) === null) return true;
    const answered = said.filter(
      (event) => String(event["id"] ?? "").startsWith(TURN) && !("method" in event),
    );
    if (answered.length < told) return false;
    const completed = codexCompleted(said);
    const turns = answered.flatMap((event) => {
      const id = turnId(isRecord(event["result"]) ? event["result"] : {});
      return id === null ? [] : [id];
    });
    return codexRunning(said) === null && turns.every((turn) => completed.has(turn));
  },
  outcome: (said, stopped) => {
    const session = codexThread(said);
    if (marked(said, NOT_INSTALLED)) return notInstalled("Codex");
    const keyRefused = codexKeyRefused(said);
    if (keyRefused !== null) {
      return ended("failed", `Codex refused the OpenAI API key: ${keyRefused}`, "bad_key", session);
    }
    const opened = codexAnswer(said, THREAD);
    if (opened !== null && isRecord(opened["error"])) {
      const why = String(opened["error"]["message"] ?? "");
      return ended("failed", `Codex couldn't take the job's thread: ${why}`, null, session);
    }
    const ends = said.filter((event) => event["method"] === "turn/completed");
    const last = ends.at(-1);
    const refused = said.map(codexError).find((words) => words.includes(CODEX_REFUSED));
    const byKey = marked(said, BY_KEY);
    const trouble = refused ? (byKey ? "bad_key" : "not_signed_in") : null;
    if (last) {
      const turn = isRecord(last["params"]) ? last["params"]["turn"] : null;
      const status = isRecord(turn) ? turn["status"] : null;
      if (status === "completed")
        return { ...ended("done", null, null, session), summary: codexSummary(said) };
      if (status === "interrupted") return ended("stopped", null, null, session);
      return ended("failed", codexError(last) || "Codex failed.", trouble, session);
    }
    if (refused) {
      const whose = byKey ? "the OpenAI API key" : "Codex's sign-in";
      return ended("failed", `OpenAI refused ${whose}: ${refused}`, trouble, session);
    }
    if (stopped) return ended("stopped", null, null, session);
    return ended("failed", "Codex stopped without saying how it ended.", null, session);
  },
  refused: (said) => {
    if (codexKeyRefused(said) !== null) return "bad_key";
    if (!said.some((event) => codexError(event).includes(CODEX_REFUSED))) return null;
    return marked(said, BY_KEY) ? "bad_key" : "not_signed_in";
  },
  entries: (said) => codexEntries(said),
};

/** Codex's launch line run by the box's shell (`boxShellOf`), whatever the user's own shell, for
 * the substitutions and process substitution zsh and bash both have
 * (cloud_computer/cloud_computer/codex.py does the same in bash). */
function launcher(script: string): string {
  const { program, args } = boxShellOf(process.platform)(script);
  return [program, ...args].map(quoted).join(" ");
}

/** The script starting Codex's app server: on the user's kept sign-in when Codex has one (`codex
 * login status`, which reads no key from the environment), else, with an OpenAI API key in their
 * environment (`CODEX_API_KEY`, then `OPENAI_API_KEY`, as `codex exec` read them), signed in with
 * it in memory alone: the credential store `ephemeral` and `account/login/start`, its line built
 * by the shell from the variable and fed straight to Codex, so the key is never written to a file,
 * a log or a command line. With neither it starts on the user's own settings and Codex says it
 * isn't signed in. Which it took is written first; Codex is told its handshake, the sign-in by
 * key, then what the job tells it. */
function codexLaunch(spec: SessionSpec): string {
  const codex = quoted(spec.binary);
  const output = quoted(spec.output);
  const handshake = HANDSHAKE.map((line) => quoted(JSON.stringify(line))).join(" ");
  const login = {
    id: LOGIN,
    method: "account/login/start",
    params: { type: "apiKey", apiKey: "%s" },
  };
  return [
    'k=$CODEX_API_KEY; [ -n "$k" ] || k=$OPENAI_API_KEY',
    // Codex copies its environment to disk (`~/.codex/shell_snapshots`) and reads no key from it:
    // its own variable is left out; the user's OPENAI_API_KEY stays for their own programs.
    "unset CODEX_API_KEY",
    `if [ -n "$k" ] && ! ${codex} login status >/dev/null 2>&1; then`,
    `  echo ${quoted(JSON.stringify(BY_KEY))} >>${output}`,
    `  set -- -c 'cli_auth_credentials_store="ephemeral"'`,
    '  k="${k//\\\\/\\\\\\\\}"; k="${k//\\"/\\\\\\"}"',
    "else",
    `  k=; echo ${quoted(JSON.stringify(BY_SIGN_IN))} >>${output}; set --`,
    "fi",
    `exec ${codex} app-server "$@" < <(printf '%s\\n' ${handshake};` +
      ` [ -z "$k" ] || printf ${quoted(`${JSON.stringify(login)}\\n`)} "$k"; exec cat)` +
      ` >>${output} 2>>${quoted(spec.log)}`,
  ].join("\n");
}

function codexKeyRefused(said: Line[]): string | null {
  const answer = codexAnswer(said, LOGIN);
  if (answer !== null && isRecord(answer["error"])) {
    return String(answer["error"]["message"] ?? "");
  }
  const completed = said.find((event) => event["method"] === "account/login/completed");
  const params = completed && isRecord(completed["params"]) ? completed["params"] : null;
  if (params === null || params["success"] !== false) return null;
  return String(params["error"] ?? "it couldn't sign in");
}

function codexEntries(said: Line[]): CodingTranscriptEntry[] {
  const kept: Said[] = [];
  let open = false;
  const reply = (): Said => {
    const last = kept.at(-1);
    if (open && last) return last;
    const made = message("assistant");
    kept.push(made);
    open = true;
    return made;
  };
  const ran = (tool: string, title: string, failed: boolean, output?: string) =>
    reply().tools.push(step(tool, failed ? "error" : "completed", title, output));
  for (const event of said) {
    const params = isRecord(event["params"]) ? event["params"] : {};
    if (event["method"] === "turn/completed") {
      const turn = isRecord(params["turn"]) ? params["turn"] : {};
      if (turn["status"] === "failed") {
        kept.push(message("assistant"));
        open = false;
      }
      continue;
    }
    if (event["method"] !== "item/completed" || !isRecord(params["item"])) continue;
    const item = params["item"];
    const failed = item["status"] === "failed";
    switch (item["type"]) {
      case "userMessage":
        kept.push(message("user", textOf(blocks(item))));
        open = false;
        break;
      case "agentMessage":
        reply().texts.push(String(item["text"] ?? ""));
        open = false;
        break;
      case "reasoning":
        reply();
        break;
      case "commandExecution": {
        const exit = item["exitCode"];
        const raw = item["aggregatedOutput"] ?? item["output"];
        const output = typeof raw === "string" ? raw : undefined;
        ran(
          "exec_command",
          String(item["command"] ?? ""),
          (exit !== 0 && exit !== null && exit !== undefined) || failed,
          output,
        );
        break;
      }
      case "fileChange": {
        const changes = Array.isArray(item["changes"]) ? item["changes"].filter(isRecord) : [];
        ran("apply_patch", changes.map((each) => String(each["path"] ?? "")).join(", "), failed);
        break;
      }
      case "mcpToolCall": {
        const name = `${String(item["server"] ?? "")}.${String(item["tool"] ?? "")}`;
        ran(name, name, failed);
        break;
      }
      case "webSearch":
        ran("web_search", String(item["query"] ?? ""), false);
        break;
    }
  }
  return asEntries(kept);
}

/** What a call OpenAI refused looks like in Codex's errors: its sign-in was refused. */
const CODEX_REFUSED = "401 Unauthorized";

export type OwnAgent = Exclude<MacCodingAgent, "atlas">;

export const PROGRAMS: Record<OwnAgent, Program> = {
  pi: piProgram,
  claude_code: claudeCode,
  codex,
  acp: acpProgram,
};

function ended(
  state: Outcome["state"],
  error: string | null,
  trouble: Outcome["trouble"],
  session: string | null,
): Outcome {
  return { state, error, trouble, session, summary: "" };
}

function firstString(said: Line[], key: string): string | null {
  for (const event of said) {
    const value = event[key];
    if (typeof value === "string" && value) return value;
  }
  return null;
}

function codexAnswer(said: Line[], request: string): Line | null {
  return said.find((event) => event["id"] === request && !("method" in event)) ?? null;
}

function codexThread(said: Line[]): string | null {
  const answer = codexAnswer(said, THREAD);
  const result = answer && isRecord(answer["result"]) ? answer["result"] : null;
  const thread = result && isRecord(result["thread"]) ? result["thread"] : null;
  return thread && typeof thread["id"] === "string" ? thread["id"] : null;
}

function turnId(holder: Line): string | null {
  const turn = holder["turn"];
  return isRecord(turn) && typeof turn["id"] === "string" ? turn["id"] : null;
}

function codexCompleted(said: Line[]): Set<string> {
  return new Set(
    said.flatMap((event) => {
      if (event["method"] !== "turn/completed" || !isRecord(event["params"])) return [];
      const id = turnId(event["params"]);
      return id === null ? [] : [id];
    }),
  );
}

function codexRunning(said: Line[]): string | null {
  const completed = codexCompleted(said);
  const started = [...said].reverse().find((event) => event["method"] === "turn/started");
  if (!started || !isRecord(started["params"])) return null;
  const id = turnId(started["params"]);
  return id === null || completed.has(id) ? null : id;
}

function codexError(event: Line): string {
  const params = isRecord(event["params"]) ? event["params"] : {};
  if (event["method"] === "error" && isRecord(params["error"])) {
    return String(params["error"]["message"] ?? "");
  }
  if (event["method"] === "turn/completed" && isRecord(params["turn"])) {
    const error = params["turn"]["error"];
    return isRecord(error) ? String(error["message"] ?? "") : "";
  }
  return "";
}

function codexSummary(said: Line[]): string {
  for (const event of [...said].reverse()) {
    const params = isRecord(event["params"]) ? event["params"] : null;
    const item = params?.["item"];
    if (event["method"] === "item/completed" && isRecord(item) && item["type"] === "agentMessage") {
      return String(item["text"] ?? "");
    }
  }
  return "";
}
