// Pi (`pi --mode rpc`) open-source coding harness driver for local macOS and Linux coding jobs.
import { dirname, join } from "node:path";
import type { CodingTranscriptEntry, MacCodingTrouble } from "../../contract/generated";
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

function piEntries(said: Line[]): CodingTranscriptEntry[] {
  const kept: Said[] = [];
  let pendingTools: ReturnType<typeof step>[] = [];
  for (const event of said) {
    const kind = event["type"];
    if (kind === "tool_execution_start") {
      const tool = String(event["toolName"] ?? event["tool"] ?? "tool");
      const args = isRecord(event["args"]) ? event["args"] : {};
      pendingTools.push(step(tool, "running", target(args) || tool));
    } else if (kind === "tool_execution_end") {
      const tool = String(event["toolName"] ?? event["tool"] ?? "tool");
      const failed = Boolean(event["isError"]);
      for (let i = pendingTools.length - 1; i >= 0; i -= 1) {
        const current = pendingTools[i];
        if (current && current.tool === tool && current.status === "running") {
          pendingTools[i] = { ...current, status: failed ? "error" : "completed" };
          break;
        }
      }
    } else if (kind === "message_end" && isRecord(event["message"])) {
      const msg = event["message"];
      const role = msg["role"];
      const text = piMessageText(msg);
      if (role === "user" && text) {
        kept.push(message("user", text));
      } else if (role === "assistant") {
        const entry = message("assistant", text);
        entry.tools.push(...pendingTools);
        pendingTools = [];
        if (entry.texts.length > 0 || entry.tools.length > 0) kept.push(entry);
      }
    } else if (piAgentEnded(event) && pendingTools.length > 0) {
      const entry = message("assistant");
      entry.tools.push(...pendingTools);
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
    const sessionDir = join(dirname(spec.repository), STATE, `pi-${spec.session ?? "default"}`);
    const flags = ["--mode", "rpc", "--session-dir", sessionDir];
    if (spec.resume) flags.push("--continue");
    if (spec.model) flags.push("--model", spec.model);
    if (spec.brief) flags.push("--append-system-prompt", spec.brief);
    const command =
      check +
      `mkdir -p ${quoted(sessionDir)} && cd ${quoted(spec.repository)} && exec ${quoted(spec.binary)} ${flags.map(quoted).join(" ")}`;
    return { command, env: {} };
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
