// Generic Agent Client Protocol (ACP) JSON-RPC 2.0 stdio driver for user-configured open-source
// coding harnesses on macOS and Linux.
import type {
  CodingJobPermissionDecision,
  CodingPendingPermission,
  CodingPermissionOption,
  CodingPermissionOptionKind,
  CodingTranscriptEntry,
  MacCodingTrouble,
} from "../../contract/generated";
import { isRecord } from "../../shared/narrow";
import { COMPUTER } from "../computer-word";
import {
  type CodingJobMode,
  type Line,
  type Outcome,
  type Program,
  type SessionSpec,
  type Shown,
  quoted,
} from "./program-types";
import { asEntries, type Said, said as message, step, target } from "./transcript";

const NOT_INSTALLED = { type: "atlas", subtype: "not_installed" };
const INIT = "init-1";
const SESSION = "sess-1";
const MODEL = "model-1";
const TURN_PREFIX = "turn-";

const AUTH_HINTS = [
  "invalid api key",
  "incorrect api key",
  "authentication_error",
  "unauthorized",
  "401",
  "bad api key",
];
const NO_KEY_HINTS = [
  "auth required",
  "authentication required",
  "not authenticated",
  "not logged in",
  "no api key",
  "missing api key",
];

function initializeRequest(): Line {
  return {
    jsonrpc: "2.0",
    id: INIT,
    method: "initialize",
    params: {
      protocolVersion: 1,
      clientCapabilities: {
        fs: { readTextFile: false, writeTextFile: false },
        terminal: false,
      },
      clientInfo: { name: "atlas", version: "1.0.0" },
    },
  };
}

function answerOf(said: Line[], requestId: string): Line | null {
  for (const event of said) {
    if (!("method" in event) && event["id"] === requestId) return event;
  }
  return null;
}

function lastTurnReply(said: Line[]): Line | null {
  for (const event of [...said].reverse()) {
    if (
      !("method" in event) &&
      typeof event["id"] === "string" &&
      event["id"].startsWith(TURN_PREFIX)
    ) {
      return event;
    }
  }
  return null;
}

function sessionIdOf(said: Line[]): string | null {
  const reply = answerOf(said, SESSION);
  if (!reply || "error" in reply) return null;
  const result = isRecord(reply["result"]) ? reply["result"] : null;
  const sid = result?.["sessionId"];
  return typeof sid === "string" && sid ? sid : null;
}

function rpcError(raw: unknown): { code: number | null; message: string } {
  if (isRecord(raw)) {
    const code = typeof raw["code"] === "number" ? raw["code"] : null;
    const msg =
      typeof raw["message"] === "string" && raw["message"] ? raw["message"] : "ACP harness error.";
    return { code, message: msg };
  }
  return { code: null, message: String(raw) };
}

function troubleOf(code: number | null, messageText: string): MacCodingTrouble | null {
  if (code === -32000) return "not_signed_in";
  const lower = messageText.toLowerCase();
  if (NO_KEY_HINTS.some((hint) => lower.includes(hint))) return "not_signed_in";
  if (AUTH_HINTS.some((hint) => lower.includes(hint))) return "bad_key";
  return null;
}

const PLAN_READ_ONLY_KINDS = new Set(["read", "search", "think"]);

export function acpRequestKey(id: unknown): string {
  return typeof id === "string" ? id : JSON.stringify(id);
}

function isAnswered(id: unknown, answered: ReadonlySet<string>): boolean {
  return answered.has(acpRequestKey(id)) || answered.has(JSON.stringify(id));
}

function isReadOnlyPermission(params: unknown): boolean {
  if (!isRecord(params)) return false;
  const toolCall = isRecord(params["toolCall"]) ? params["toolCall"] : null;
  const kind =
    typeof toolCall?.["kind"] === "string"
      ? toolCall["kind"].toLowerCase()
      : typeof params["kind"] === "string"
        ? params["kind"].toLowerCase()
        : "";
  return PLAN_READ_ONLY_KINDS.has(kind);
}

function permissionOptionKind(raw: unknown): CodingPermissionOptionKind | undefined {
  if (typeof raw !== "string") return undefined;
  switch (raw) {
    case "allow_once":
    case "allow_always":
    case "reject_once":
    case "reject_always":
    case "other":
      return raw;
    default:
      return "other";
  }
}

function parsePermissionOptions(params: Record<string, unknown>): CodingPermissionOption[] {
  if (!Array.isArray(params["options"])) return [];
  const options: CodingPermissionOption[] = [];
  for (const raw of params["options"]) {
    if (!isRecord(raw)) continue;
    const rawId = raw["optionId"] ?? raw["id"];
    if (typeof rawId !== "string" || !rawId) continue;
    const rawLabel = raw["name"] ?? raw["label"] ?? raw["kind"] ?? rawId;
    const kind = permissionOptionKind(raw["kind"]);
    options.push({
      id: rawId,
      label: String(rawLabel),
      ...(kind ? { kind } : {}),
    });
  }
  return options;
}

/** Returns the first unanswered ACP `session/request_permission` prompt, or null when none
 * waits. */
export function pendingPermissionOf(
  said: Line[],
  answered: ReadonlySet<string>,
): CodingPendingPermission | null {
  for (const event of said) {
    if (event["method"] !== "session/request_permission" || !("id" in event)) continue;
    if (isAnswered(event["id"], answered)) continue;
    const params = isRecord(event["params"]) ? event["params"] : {};
    const toolCall = isRecord(params["toolCall"]) ? params["toolCall"] : null;
    const rawInput = isRecord(toolCall?.["rawInput"])
      ? toolCall["rawInput"]
      : isRecord(params["rawInput"])
        ? params["rawInput"]
        : {};
    const tool = String(
      toolCall?.["kind"] ?? toolCall?.["name"] ?? params["tool"] ?? toolCall?.["title"] ?? "tool",
    );
    const title = String(toolCall?.["title"] ?? params["title"] ?? tool);
    const command =
      typeof rawInput["command"] === "string"
        ? rawInput["command"]
        : typeof params["command"] === "string"
          ? params["command"]
          : target(rawInput) || null;
    const options = parsePermissionOptions(params);
    return {
      request_id: acpRequestKey(event["id"]),
      tool,
      title,
      ...(command ? { command } : { command: null }),
      options,
    };
  }
  return null;
}

/** Finds an unanswered ACP permission request by `requestId` so its original JSON-RPC id and
 * options can be answered cleanly. */
export function findPendingPermissionEvent(
  said: Line[],
  answered: ReadonlySet<string>,
  requestId: string,
): { rawId: unknown; options: CodingPermissionOption[] } | null {
  for (const event of said) {
    if (event["method"] !== "session/request_permission" || !("id" in event)) continue;
    if (isAnswered(event["id"], answered)) continue;
    if (acpRequestKey(event["id"]) !== requestId && JSON.stringify(event["id"]) !== requestId) {
      continue;
    }
    const params = isRecord(event["params"]) ? event["params"] : {};
    return { rawId: event["id"], options: parsePermissionOptions(params) };
  }
  return null;
}

/** Builds the JSON-RPC 2.0 response line answering an ACP `session/request_permission` call. */
export function permissionReplyLine(
  requestId: string | number,
  decision: CodingJobPermissionDecision,
  optionId?: string | null,
): Line {
  if (decision === "deny") {
    return {
      jsonrpc: "2.0",
      id: requestId,
      result: { outcome: { outcome: "cancelled" } },
    };
  }
  if (optionId) {
    return {
      jsonrpc: "2.0",
      id: requestId,
      result: { outcome: { outcome: "selected", optionId } },
    };
  }
  return {
    jsonrpc: "2.0",
    id: requestId,
    result: { outcome: { kind: decision } },
  };
}

function permissionOutcome(params: unknown): Record<string, unknown> {
  if (!isRecord(params) || !Array.isArray(params["options"])) return { outcome: "cancelled" };
  const options = params["options"].filter(isRecord);
  if (options.length === 0) return { outcome: "cancelled" };
  const preferred =
    options.find((opt) => opt["kind"] === "allow_always" || opt["kind"] === "allow_once") ??
    options[0];
  if (!preferred) return { outcome: "cancelled" };
  const optionId = preferred["optionId"] ?? preferred["id"];
  if (typeof optionId === "string" && optionId) {
    return { outcome: "selected", optionId };
  }
  if (typeof preferred["kind"] === "string") {
    return { kind: preferred["kind"] };
  }
  return { outcome: "cancelled" };
}

function chunkText(update: Record<string, unknown>): string {
  const content = update["content"];
  if (isRecord(content) && typeof content["text"] === "string") return content["text"];
  if (typeof update["text"] === "string") return update["text"];
  return "";
}

function extractItemText(item: unknown): string {
  if (item === null || item === undefined) return "";
  if (typeof item === "string") return item.trim();
  if (!isRecord(item)) return String(item);
  if (typeof item["text"] === "string") {
    const trimmed = item["text"].trim();
    if (trimmed) return trimmed;
  }
  if (isRecord(item["content"]) && typeof item["content"]["text"] === "string") {
    const trimmed = item["content"]["text"].trim();
    if (trimmed) return trimmed;
  }
  return Object.keys(item).length > 0 ? JSON.stringify(item) : "";
}

function extractText(raw: unknown): string {
  if (raw === null || raw === undefined) return "";
  if (typeof raw === "string") return raw.trim();
  if (typeof raw === "number" || typeof raw === "boolean") return String(raw);
  if (Array.isArray(raw)) {
    return raw.map(extractItemText).filter(Boolean).join("\n").trim();
  }
  if (isRecord(raw)) {
    if (typeof raw["text"] === "string") {
      const trimmed = raw["text"].trim();
      if (trimmed) return trimmed;
    }
    if (isRecord(raw["content"]) && typeof raw["content"]["text"] === "string") {
      const trimmed = raw["content"]["text"].trim();
      if (trimmed) return trimmed;
    }
    if (Array.isArray(raw["content"])) return extractText(raw["content"]);
    if (Object.keys(raw).length > 0) return JSON.stringify(raw);
  }
  return "";
}

function acpToolOutput(update: Record<string, unknown>): string | undefined {
  for (const field of ["rawOutput", "output", "content"] as const) {
    const text = extractText(update[field]);
    if (text) return text;
  }
  return undefined;
}

function acpEntries(said: Line[]): CodingTranscriptEntry[] {
  const kept: Said[] = [];
  let textBuf: string[] = [];
  let tools: ReturnType<typeof step>[] = [];
  let toolById = new Map<string, number>();

  const flush = () => {
    const joined = textBuf.join("").trim();
    if (joined || tools.length > 0) {
      const entry = message("assistant", joined);
      entry.tools.push(...tools);
      kept.push(entry);
    }
    textBuf = [];
    tools = [];
    toolById = new Map();
  };

  for (const event of said) {
    if (event["method"] === "session/update" && isRecord(event["params"])) {
      const update = isRecord(event["params"]["update"]) ? event["params"]["update"] : null;
      if (!update) continue;
      const kind = String(update["sessionUpdate"] ?? update["type"] ?? "");
      if (kind === "agent_message_chunk") {
        const chunk = chunkText(update);
        if (chunk) textBuf.push(chunk);
      } else if (kind === "tool_call") {
        const callId = String(update["toolCallId"] ?? `call-${tools.length + 1}`);
        const toolName = String(update["title"] ?? update["kind"] ?? "tool");
        const rawInput = isRecord(update["rawInput"]) ? update["rawInput"] : {};
        const status =
          update["status"] === "failed" || update["status"] === "error"
            ? "error"
            : update["status"] === "completed"
              ? "completed"
              : "running";
        const idx = tools.length;
        tools.push(step(toolName, status, target(rawInput) || toolName, acpToolOutput(update)));
        toolById.set(callId, idx);
      } else if (kind === "tool_call_update") {
        const callId = String(update["toolCallId"] ?? "");
        const idx = toolById.get(callId);
        const existing = idx === undefined ? undefined : tools[idx];
        if (idx !== undefined && existing) {
          const nextTool =
            typeof update["title"] === "string" && update["title"]
              ? update["title"]
              : existing.tool;
          const nextStatus =
            update["status"] === "failed" || update["status"] === "error"
              ? "error"
              : update["status"] === "completed"
                ? "completed"
                : existing.status;
          const nextOutput = acpToolOutput(update) ?? existing.output ?? undefined;
          tools[idx] = step(nextTool, nextStatus, existing.title, nextOutput);
        }
      }
    } else if (
      !("method" in event) &&
      typeof event["id"] === "string" &&
      event["id"].startsWith(TURN_PREFIX)
    ) {
      flush();
    }
  }
  flush();
  return asEntries(kept);
}

function acpSummary(said: Line[]): string {
  const entries = acpEntries(said);
  for (const entry of [...entries].reverse()) {
    if (entry.role === "assistant" && entry.text) return entry.text;
  }
  return "";
}

export const acpProgram: Program = {
  name: "ACP harness",
  command: "",
  newSession: () => null,
  process: (spec: SessionSpec) => {
    const marker = quoted(JSON.stringify(NOT_INSTALLED));
    const check = `[ -x ${quoted(spec.binary)} ] || { echo ${marker} >>${quoted(spec.output)}; exit 3; }; `;
    const args = spec.harness?.args ?? [];
    const argv = [quoted(spec.binary), ...args.map(quoted)].join(" ");
    const initLine = quoted(JSON.stringify(initializeRequest()));
    const command =
      check +
      `cd ${quoted(spec.repository)} && (printf '%s\\n' ${initLine}; exec cat) | exec ${argv}`;
    const env: Record<string, string> = spec.mcp
      ? { ATLAS_MCP_URL: spec.mcp.url, ATLAS_MCP_TOKEN: spec.mcp.token }
      : {};
    return { command, env };
  },
  opening: (spec: SessionSpec, said: Line[]) => {
    const initReply = answerOf(said, INIT);
    if (!initReply) return null;
    if ("error" in initReply) return [];
    const result = isRecord(initReply["result"]) ? initReply["result"] : null;
    const caps =
      result && isRecord(result["agentCapabilities"]) ? result["agentCapabilities"] : null;
    const canLoad = Boolean(caps?.["loadSession"]);
    const mcpServers = spec.mcp
      ? [
          {
            name: "atlas",
            type: "http",
            url: spec.mcp.url,
            headers: [{ name: "Authorization", value: `Bearer ${spec.mcp.token}` }],
          },
        ]
      : [];
    if (spec.resume && spec.session && canLoad) {
      return [
        {
          jsonrpc: "2.0",
          id: SESSION,
          method: "session/load",
          params: { sessionId: spec.session, cwd: spec.repository, mcpServers },
        },
      ];
    }
    return [
      {
        jsonrpc: "2.0",
        id: SESSION,
        method: "session/new",
        params: { cwd: spec.repository, mcpServers },
      },
    ];
  },
  tell: (said: Line[], number: number, text: string, shown: Shown[], model?: string | null) => {
    const sessionId = sessionIdOf(said);
    if (!sessionId) return null;
    const prompt: Record<string, unknown>[] = [{ type: "text", text }];
    for (const each of shown) {
      prompt.push({ type: "image", data: each.data, mimeType: each.mediaType });
    }
    const lines: Line[] = [];
    const modelId = model?.trim();
    if (number === 1 && modelId) {
      lines.push({
        jsonrpc: "2.0",
        id: MODEL,
        method: "session/set_model",
        params: { sessionId, modelId },
      });
    }
    lines.push({
      jsonrpc: "2.0",
      id: `${TURN_PREFIX}${number}`,
      method: "session/prompt",
      params: { sessionId, prompt },
    });
    return lines;
  },
  interrupt: (said: Line[]) => {
    const sessionId = sessionIdOf(said);
    if (!sessionId) return [];
    return [{ jsonrpc: "2.0", method: "session/cancel", params: { sessionId } }];
  },
  answers: (said: Line[], answered: ReadonlySet<string>, mode: CodingJobMode = "auto") => {
    const replies: [string, Line][] = [];
    for (const event of said) {
      if (!("id" in event) || typeof event["method"] !== "string") continue;
      if (isAnswered(event["id"], answered)) continue;
      const key = acpRequestKey(event["id"]);
      if (event["method"] === "session/request_permission") {
        if (mode === "build") continue;
        const outcome =
          mode === "plan" && !isReadOnlyPermission(event["params"])
            ? { outcome: "cancelled" }
            : permissionOutcome(event["params"]);
        replies.push([
          key,
          {
            jsonrpc: "2.0",
            id: event["id"],
            result: { outcome },
          },
        ]);
      } else {
        replies.push([
          key,
          {
            jsonrpc: "2.0",
            id: event["id"],
            error: { code: -32601, message: "Atlas coding jobs run headless inside a sandbox." },
          },
        ]);
      }
    }
    return replies;
  },
  idle: (said: Line[], told: number) => {
    const initReply = answerOf(said, INIT);
    if (initReply && "error" in initReply) return true;
    const sessReply = answerOf(said, SESSION);
    if (!sessReply) return false;
    if ("error" in sessReply) return true;
    if (told === 0) return true;
    return answerOf(said, `${TURN_PREFIX}${told}`) !== null;
  },
  outcome: (said: Line[], stopped: boolean): Outcome => {
    if (said.some((e) => e["type"] === "atlas" && e["subtype"] === "not_installed")) {
      return {
        state: "failed",
        error: `The configured ACP coding harness isn't installed on this ${COMPUTER}.`,
        trouble: "not_installed",
        session: null,
        summary: "",
      };
    }
    for (const reqId of [INIT, SESSION]) {
      const reply = answerOf(said, reqId);
      if (reply && "error" in reply) {
        const err = rpcError(reply["error"]);
        return {
          state: "failed",
          error: err.message,
          trouble: troubleOf(err.code, err.message),
          session: null,
          summary: "",
        };
      }
    }
    const lastTurn = lastTurnReply(said);
    const sid = sessionIdOf(said);
    if (lastTurn) {
      if ("error" in lastTurn) {
        const err = rpcError(lastTurn["error"]);
        return {
          state: "failed",
          error: err.message,
          trouble: troubleOf(err.code, err.message),
          session: sid,
          summary: acpSummary(said),
        };
      }
      const result = isRecord(lastTurn["result"]) ? lastTurn["result"] : null;
      const stopReason = typeof result?.["stopReason"] === "string" ? result["stopReason"] : "";
      if (stopReason === "cancelled" || stopped) {
        return {
          state: "stopped",
          error: null,
          trouble: null,
          session: sid,
          summary: acpSummary(said),
        };
      }
      return { state: "done", error: null, trouble: null, session: sid, summary: acpSummary(said) };
    }
    if (stopped) {
      return {
        state: "stopped",
        error: null,
        trouble: null,
        session: sid,
        summary: acpSummary(said),
      };
    }
    return {
      state: "failed",
      error: "The ACP coding harness ended before finishing its turn.",
      trouble: null,
      session: sid,
      summary: acpSummary(said),
    };
  },
  refused: (said: Line[]): MacCodingTrouble | null => {
    for (const event of said) {
      if (!("error" in event) || "method" in event) continue;
      const id = typeof event["id"] === "string" ? event["id"] : "";
      // Errors on optional `session/set_model` (`model-1`, e.g. -32601 Method not found) are
      // non-fatal and must not abort the turn.
      if (id === MODEL) continue;
      if (id === INIT || id === SESSION || id.startsWith(TURN_PREFIX)) {
        const err = rpcError(event["error"]);
        const trouble = troubleOf(err.code, err.message);
        if (trouble !== null) return trouble;
      }
    }
    return null;
  },
  entries: acpEntries,
};
