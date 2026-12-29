// Pi (`pi --mode rpc`) open-source coding harness driver for local macOS and Linux coding jobs.
import { closeSync, constants, fstatSync, openSync, writeSync } from "node:fs";
import { dirname, join } from "node:path";
import type {
  CodingRelay,
  CodingTranscriptEntry,
  MacCodingTrouble,
} from "../../contract/generated";
import { isRecord } from "../../shared/narrow";
import { COMPUTER } from "../computer-word";
import { STATE } from "./box";
import {
  type Line,
  type Outcome,
  type Program,
  type SessionSpec,
  type Shown,
  quoted,
} from "./program-types";
import { asEntries, type Said, said as message, step, target } from "./transcript";
import { NotHanded, ownFolder } from "./uploads";

const NOT_INSTALLED = { type: "atlas", subtype: "not_installed" };
const AUTH_HINTS = [
  "invalid api key",
  "incorrect api key",
  "authentication_error",
  "unauthorized",
  "401",
  "bad api key",
];
const NO_KEY_HINTS = [
  "no api key",
  "missing api key",
  "api key not found",
  "not logged in",
  "not authenticated",
];

function piAgentEnded(event: Line): boolean {
  return event["type"] === "agent_end" && !event["willRetry"];
}

function piRunning(said: Line[]): boolean {
  const starts = said.filter((event) => event["type"] === "agent_start").length;
  const ends = said.filter(piAgentEnded).length;
  return starts > ends;
}

function piPromptFailed(said: Line[]): string | null {
  for (const event of [...said].reverse()) {
    if (
      event["type"] === "response" &&
      (event["command"] === "prompt" || event["command"] === "steer") &&
      event["success"] === false
    ) {
      return String(event["error"] ?? "Pi refused the prompt.");
    }
  }
  return null;
}

function piMessageText(raw: Record<string, unknown>): string {
  const content = raw["content"];
  if (typeof content === "string") return content.trim();
  if (Array.isArray(content)) {
    const parts: string[] = [];
    for (const block of content) {
      if (isRecord(block) && block["type"] === "text" && typeof block["text"] === "string") {
        parts.push(block["text"]);
      }
    }
    return parts.join("\n").trim();
  }
  return "";
}

function piLastAssistantError(said: Line[]): string | null {
  for (const event of [...said].reverse()) {
    if (event["type"] === "message_end" && isRecord(event["message"])) {
      const msg = event["message"];
      if (
        msg["role"] === "assistant" &&
        typeof msg["errorMessage"] === "string" &&
        msg["errorMessage"]
      ) {
        return msg["errorMessage"];
      }
    }
    if (piAgentEnded(event) && Array.isArray(event["messages"])) {
      const messages: unknown[] = event["messages"];
      for (let i = messages.length - 1; i >= 0; i -= 1) {
        const msg = messages[i];
        if (
          isRecord(msg) &&
          msg["role"] === "assistant" &&
          typeof msg["errorMessage"] === "string" &&
          msg["errorMessage"]
        ) {
          return msg["errorMessage"];
        }
      }
    }
  }
  return null;
}

function piLastSummary(said: Line[]): string {
  for (const event of [...said].reverse()) {
    if (event["type"] === "message_end" && isRecord(event["message"])) {
      const msg = event["message"];
      if (msg["role"] === "assistant") {
        const text = piMessageText(msg);
        if (text) return text;
      }
    }
    if (piAgentEnded(event) && Array.isArray(event["messages"])) {
      const text = lastAssistantText(event["messages"]);
      if (text) return text;
    }
  }
  return "";
}

function lastAssistantText(messages: unknown[]): string {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const msg = messages[i];
    if (!isRecord(msg) || msg["role"] !== "assistant") continue;
    const text = piMessageText(msg);
    if (text) return text;
  }
  return "";
}

function piTrouble(text: string): MacCodingTrouble | null {
  const lower = text.toLowerCase();
  if (NO_KEY_HINTS.some((hint) => lower.includes(hint))) return "not_signed_in";
  if (AUTH_HINTS.some((hint) => lower.includes(hint))) return "bad_key";
  return null;
}

function piToolOutput(raw: unknown): string | undefined {
  if (raw === null || raw === undefined) return undefined;
  if (typeof raw === "string") return raw.trim() || undefined;
  if (typeof raw === "number" || typeof raw === "boolean") return String(raw);
  if (Array.isArray(raw)) {
    const parts: string[] = [];
    for (const item of raw) {
      if (typeof item === "string") {
        if (item.trim()) parts.push(item.trim());
      } else if (isRecord(item) && typeof item["text"] === "string") {
        if (item["text"].trim()) parts.push(item["text"].trim());
      } else if (isRecord(item) && Object.keys(item).length > 0) {
        parts.push(JSON.stringify(item));
      }
    }
    const joined = parts.join("\n").trim();
    return joined || undefined;
  }
  if (isRecord(raw)) {
    const fromContent = piMessageText(raw);
    if (fromContent) return fromContent;
    if (typeof raw["text"] === "string" && raw["text"].trim()) return raw["text"].trim();
    if (typeof raw["output"] === "string" && raw["output"].trim()) return raw["output"].trim();
    if (Object.keys(raw).length > 0) return JSON.stringify(raw);
  }
  return undefined;
}

/** Builds Pi's `models.json` pointing provider `atlas` at Atlas's loopback model relay. */
export function piRelayModelsConfig(relay: CodingRelay): Record<string, unknown> {
  const isMessages = relay.wire === "messages";
  return {
    providers: {
      atlas: {
        baseUrl: isMessages ? relay.base_url.replace(/\/v1\/?$/, "") : relay.base_url,
        api: isMessages ? "anthropic-messages" : "openai-responses",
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
  };
}

function findPendingTool(
  pending: readonly { id: string | null; item: ReturnType<typeof step> }[],
  callId: string | null,
  tool: string,
): number {
  if (callId !== null) {
    for (let i = pending.length - 1; i >= 0; i -= 1) {
      if (pending[i]?.id === callId) return i;
    }
  }
  for (let i = pending.length - 1; i >= 0; i -= 1) {
    const current = pending[i]?.item;
    if (current && current.tool === tool && current.status === "running") return i;
  }
  return -1;
}

function piEntries(said: Line[]): CodingTranscriptEntry[] {
  const kept: Said[] = [];
  let pendingTools: { id: string | null; item: ReturnType<typeof step> }[] = [];
  for (const event of said) {
    const kind = event["type"];
    if (kind === "tool_execution_start") {
      const tool = String(event["toolName"] ?? event["tool"] ?? "tool");
      const args = isRecord(event["args"]) ? event["args"] : {};
      const callId =
        typeof event["toolCallId"] === "string" && event["toolCallId"] ? event["toolCallId"] : null;
      pendingTools.push({ id: callId, item: step(tool, "running", target(args) || tool) });
    } else if (kind === "tool_execution_end") {
      const tool = String(event["toolName"] ?? event["tool"] ?? "tool");
      const callId =
        typeof event["toolCallId"] === "string" && event["toolCallId"] ? event["toolCallId"] : null;
      const failed = Boolean(event["isError"]);
      const output = piToolOutput(event["result"]);
      const matchedIndex = findPendingTool(pendingTools, callId, tool);
      const matched = matchedIndex >= 0 ? pendingTools[matchedIndex] : undefined;
      if (matched) {
        pendingTools[matchedIndex] = {
          id: matched.id,
          item: step(
            matched.item.tool,
            failed ? "error" : "completed",
            matched.item.title,
            output ?? matched.item.output ?? undefined,
          ),
        };
      }
    } else if (kind === "message_end" && isRecord(event["message"])) {
      const msg = event["message"];
      const role = msg["role"];
      const text = piMessageText(msg);
      if (role === "user" && text) {
        kept.push(message("user", text));
      } else if (role === "assistant") {
        const entry = message("assistant", text);
        entry.tools.push(...pendingTools.map((each) => each.item));
        pendingTools = [];
        if (entry.texts.length > 0 || entry.tools.length > 0) kept.push(entry);
      }
    } else if (piAgentEnded(event) && pendingTools.length > 0) {
      const entry = message("assistant");
      entry.tools.push(...pendingTools.map((each) => each.item));
      pendingTools = [];
      kept.push(entry);
    }
  }
  if (kept.length === 0) {
    for (const event of said) {
      if (!piAgentEnded(event) || !Array.isArray(event["messages"])) continue;
      for (const msg of event["messages"]) {
        if (!isRecord(msg)) continue;
        const role = msg["role"];
        const text = piMessageText(msg);
        if ((role === "user" || role === "assistant") && text) {
          kept.push(message(role, text));
        }
      }
    }
  }
  return asEntries(kept);
}

export const piProgram: Program = {
  name: "Pi",
  command: "pi",
  newSession: () => crypto.randomUUID(),
  process: (spec: SessionSpec) => {
    const marker = quoted(JSON.stringify(NOT_INSTALLED));
    const check = `[ -x ${quoted(spec.binary)} ] || { echo ${marker} >>${quoted(spec.output)}; exit 3; }; `;
    const jobFolder = dirname(spec.repository);
    const sessionDir = join(jobFolder, STATE, `pi-${spec.session ?? "default"}`);
    const flags = ["--mode", "rpc", "--session-dir", sessionDir, "--offline"];
    const env: Record<string, string> = { PI_TELEMETRY: "0" };
    if (spec.resume) flags.push("--continue");
    if (spec.relay && !spec.model) {
      const relayDir = ownFolder(jobFolder, [STATE, "pi-relay"]);
      const modelsPath = join(relayDir, "models.json");
      const openFlags =
        constants.O_WRONLY | constants.O_CREAT | constants.O_TRUNC | (constants.O_NOFOLLOW ?? 0);
      let fd: number;
      try {
        fd = openSync(modelsPath, openFlags, 0o600);
      } catch {
        throw new NotHanded("The job's Pi relay configuration isn't a regular file of its own.");
      }
      try {
        if (!fstatSync(fd).isFile()) {
          throw new NotHanded("The job's Pi relay configuration isn't a regular file of its own.");
        }
        writeSync(fd, `${JSON.stringify(piRelayModelsConfig(spec.relay), null, 2)}\n`);
      } finally {
        closeSync(fd);
      }
      flags.push("--provider", "atlas", "--model", "coding");
      env["PI_CODING_AGENT_DIR"] = relayDir;
      env["CODING_JOB_TOKEN"] = spec.relay.token;
      env["PI_OFFLINE"] = "1";
    } else if (spec.model) {
      flags.push("--model", spec.model);
    }
    if (spec.skills) flags.push("--skill", join(spec.skills, "skills"));
    if (spec.brief) flags.push("--append-system-prompt", spec.brief);
    const command =
      check +
      `mkdir -p ${quoted(sessionDir)} && cd ${quoted(spec.repository)} && exec ${quoted(spec.binary)} ${flags.map(quoted).join(" ")}`;
    return { command, env };
  },
  opening: () => [],
  tell: (said: Line[], number: number, text: string, shown: Shown[]) => {
    const busy = piRunning(said);
    const line: Line = {
      id: `${busy ? "s" : "p"}-${number}`,
      type: busy ? "steer" : "prompt",
      message: text,
    };
    if (shown.length > 0) {
      line["images"] = shown.map((each) => ({
        type: "image",
        data: each.data,
        mimeType: each.mediaType,
      }));
    }
    return [line];
  },
  interrupt: (_said: Line[], number: number) => [{ id: `a-${number}`, type: "abort" }],
  answers: () => [],
  idle: (said: Line[], told: number) => {
    if (told === 0) return true;
    if (piPromptFailed(said) !== null) return true;
    return said.filter(piAgentEnded).length >= told;
  },
  outcome: (said: Line[], stopped: boolean): Outcome => {
    if (said.some((e) => e["type"] === "atlas" && e["subtype"] === "not_installed")) {
      return {
        state: "failed",
        error: `Pi isn't installed on this ${COMPUTER}.`,
        trouble: "not_installed",
        session: null,
        summary: "",
      };
    }
    const failed = piPromptFailed(said);
    if (failed !== null) {
      return {
        state: "failed",
        error: failed,
        trouble: piTrouble(failed),
        session: null,
        summary: "",
      };
    }
    const assistantError = piLastAssistantError(said);
    if (assistantError !== null) {
      const trouble = piTrouble(assistantError);
      if (trouble !== null || !stopped) {
        return { state: "failed", error: assistantError, trouble, session: null, summary: "" };
      }
    }
    if (stopped) {
      return {
        state: "stopped",
        error: null,
        trouble: null,
        session: null,
        summary: piLastSummary(said),
      };
    }
    if (said.some(piAgentEnded)) {
      return {
        state: "done",
        error: null,
        trouble: null,
        session: null,
        summary: piLastSummary(said),
      };
    }
    return {
      state: "failed",
      error: "Pi ended before finishing its turn.",
      trouble: null,
      session: null,
      summary: piLastSummary(said),
    };
  },
  refused: (said: Line[]): MacCodingTrouble | null => {
    const failed = piPromptFailed(said);
    if (failed !== null) return piTrouble(failed);
    const assistantError = piLastAssistantError(said);
    if (assistantError !== null) return piTrouble(assistantError);
    return null;
  },
  entries: piEntries,
};
