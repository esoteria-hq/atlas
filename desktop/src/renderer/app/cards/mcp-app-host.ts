// What Atlas's window answers an MCP App card's frame: the MCP Apps messages, JSON-RPC 2.0 over
// postMessage.
import type { JsonValue, McpAppCard } from "../../../contract/generated";
import { isRecord } from "../../../shared/narrow";
import { DISPLAY_MODES, type DisplayMode, hostContext, type ViewBox } from "../views/host-context";
import { OUT_OF_DATE } from "../views/view-words";
import { COMPOSER_PREFILL_MAX_LENGTH, sanitizePrefillText } from "./mcp-composer-prefill";

type JsonObject = { [key: string]: JsonValue };

/**
 * Whether a frame's message part is plain JSON: a structured clone may also carry dates, maps or
 * cycles.
 */
function isJson(value: unknown, depth = 0): value is JsonValue {
  if (depth > 32) return false;
  if (value === null || ["string", "boolean"].includes(typeof value)) return true;
  if (typeof value === "number") return Number.isFinite(value);
  if (Array.isArray(value)) return value.every((each) => isJson(each, depth + 1));
  return isJsonObject(value, depth);
}

const isJsonObject = (value: unknown, depth = 0): value is JsonObject =>
  isRecord(value) &&
  Object.getPrototypeOf(value) === Object.prototype &&
  Object.values(value).every((each) => isJson(each, depth + 1));

export const PROTOCOL_VERSION = "2026-01-26";
export const MOST_OFFERED = COMPOSER_PREFILL_MAX_LENGTH;
export const AUTO_EXPAND_MIN_HEIGHT = 160;
export const AUTO_EXPAND_FLOOR_MAX_HEIGHT = 1200;
const TALLEST_SAID = 20_000;
const AUTO_RESIZE_METHODS = new Set(["ui/size", "ui/resize", "mcp-app:resize"]);

/** Multi-monitor safe auto-expand height ceiling (at least 1200 px or 2x available screen). */
function maxAutoExpandHeight(): number {
  const avail =
    typeof window !== "undefined" &&
    typeof window.screen?.availHeight === "number" &&
    Number.isFinite(window.screen.availHeight) &&
    window.screen.availHeight > 0
      ? window.screen.availHeight
      : 0;
  return Math.max(AUTO_EXPAND_FLOOR_MAX_HEIGHT, Math.round(avail * 2));
}

/** Clamps an auto-expanding MCP App height safely between 160 px and `maxAutoExpandHeight()`. */
export function clampAutoExpandHeight(height: number): number {
  return Math.min(maxAutoExpandHeight(), Math.max(AUTO_EXPAND_MIN_HEIGHT, Math.ceil(height)));
}

type RpcId = string | number;
type Json = Record<string, unknown>;

export type HostAction =
  | { kind: "respond"; id: RpcId; result: Json }
  | { kind: "reject"; id: RpcId; code: number; message: string }
  | { kind: "notify"; method: string; params: Json }
  | { kind: "resize"; height: number; autoExpand?: boolean }
  | { kind: "listed"; modes: DisplayMode[] }
  | { kind: "initialized" }
  | { kind: "open-link"; id: RpcId; url: string }
  | { kind: "call-tool"; id: RpcId; name: string; arguments: JsonObject }
  | { kind: "display-mode"; id: RpcId; mode: DisplayMode }
  | { kind: "offer"; id: RpcId | null; text: string }
  | { kind: "share"; id: RpcId; text: string }
  | { kind: "answered"; id: RpcId };

export interface HostContext {
  card: Pick<McpAppCard, "tool_input" | "tool_result">;
  clicked: boolean;
  version: string;
  mode: DisplayMode;
  box: ViewBox;
  variables?: Record<string, string>;
  listed?: readonly DisplayMode[];
  past?: boolean;
  shares?: boolean;
}

const NOT_FOUND = -32601;
const INVALID = -32602;
const REFUSED = -32000;

function positiveHeight(source: Json): number | null {
  const direct = source["height"];
  if (typeof direct === "number" && Number.isFinite(direct) && direct > 0) return direct;
  const payload = source["payload"];
  if (isRecord(payload)) {
    const nested = payload["height"];
    if (typeof nested === "number" && Number.isFinite(nested) && nested > 0) return nested;
  }
  return null;
}

/** What the window does for one message from the frame; nothing for one it doesn't know. */
export function answer(message: unknown, context: HostContext): HostAction[] {
  if (!isRecord(message)) return [];
  if (message["jsonrpc"] !== "2.0") return shorthand(message, context);
  const { id, method, params } = message;
  const hasId = typeof id === "string" || typeof id === "number";
  if (typeof method !== "string")
    return hasId && ("result" in message || "error" in message) ? [{ kind: "answered", id }] : [];
  const given = isRecord(params) ? params : {};
  if (!hasId) return notified(method, given, context);
  return requested(id, method, given, context);
}

function shorthand(message: Json, context: HostContext): HostAction[] {
  const kind = message["type"];
  if (typeof kind !== "string") return [];
  if (AUTO_RESIZE_METHODS.has(kind)) {
    const height = positiveHeight(message);
    return height === null
      ? []
      : [{ kind: "resize", height: clampAutoExpandHeight(height), autoExpand: true }];
  }
  if (kind === "ui/message") {
    if (context.past || !context.clicked) return [];
    const payload = isRecord(message["payload"]) ? message["payload"] : message;
    const text = textOf(payload);
    return text === null ? [] : [{ kind: "offer", id: null, text }];
  }
  return [];
}

function notified(method: string, params: Json, context: HostContext): HostAction[] {
  if (method === "ui/notifications/initialized")
    return [
      { kind: "initialized" },
      {
        kind: "notify",
        method: "ui/notifications/tool-input",
        params: { arguments: context.card.tool_input },
      },
      {
        kind: "notify",
        method: "ui/notifications/tool-result",
        params: context.card.tool_result,
      },
    ];
  if (method === "ui/notifications/size-changed") {
    const height = params["height"];
    return typeof height === "number" && Number.isFinite(height) && height > 0
      ? [{ kind: "resize", height: Math.min(Math.ceil(height), TALLEST_SAID) }]
      : [];
  }
  if (AUTO_RESIZE_METHODS.has(method)) {
    const height = positiveHeight(params);
    return height === null
      ? []
      : [{ kind: "resize", height: clampAutoExpandHeight(height), autoExpand: true }];
  }
  if (method === "ui/message") {
    if (context.past || !context.clicked) return [];
    const text = textOf(params);
    return text === null ? [] : [{ kind: "offer", id: null, text }];
  }
  return [];
}

/** The modes a view listed that Atlas knows; none listed means inline only. */
export function listedModes(params: Json): DisplayMode[] {
  const capabilities = params["appCapabilities"];
  const listed = isRecord(capabilities) ? capabilities["availableDisplayModes"] : undefined;
  const known = Array.isArray(listed) ? DISPLAY_MODES.filter((mode) => listed.includes(mode)) : [];
  return known.length > 0 ? known : ["inline"];
}

function textOf(params: Json): string | null {
  if ("content" in params) {
    const content = params["content"];
    if (!Array.isArray(content) || content.length === 0) return null;
    const texts: string[] = [];
    for (const block of content) {
      if (!isRecord(block) || block["type"] !== "text" || typeof block["text"] !== "string")
        return null;
      texts.push(block["text"]);
    }
    return sanitizePrefillText(texts.join("\n"));
  }
  const direct = params["text"];
  if (typeof direct !== "string") return null;
  return sanitizePrefillText(direct);
}

const ACTS = new Set([
  "ui/open-link",
  "tools/call",
  "ui/request-display-mode",
  "ui/message",
  "ui/update-model-context",
]);

function requested(id: RpcId, method: string, params: Json, context: HostContext): HostAction[] {
  if (context.past && ACTS.has(method))
    return [{ kind: "reject", id, code: REFUSED, message: OUT_OF_DATE }];
  switch (method) {
    case "ui/initialize":
      return [
        { kind: "listed", modes: listedModes(params) },
        {
          kind: "respond",
          id,
          result: {
            protocolVersion: PROTOCOL_VERSION,
            hostCapabilities: {
              openLinks: {},
              serverTools: {},
              message: { text: {} },
              ...(context.shares && { updateModelContext: { text: {} } }),
            },
            hostInfo: { name: "Atlas", version: context.version },
            hostContext: hostContext(context.mode, context.box, context.variables),
          },
        },
      ];
    case "ping":
      return [{ kind: "respond", id, result: {} }];
    case "ui/size":
    case "ui/resize":
    case "mcp-app:resize": {
      const height = positiveHeight(params);
      if (height === null)
        return [{ kind: "reject", id, code: INVALID, message: "Invalid height" }];
      const clamped = clampAutoExpandHeight(height);
      return [
        { kind: "resize", height: clamped, autoExpand: true },
        { kind: "respond", id, result: { height: clamped } },
      ];
    }
    case "ui/request-display-mode": {
      // SEP-1865's answer is `{ mode }`, the mode the view is in after the ask, and nothing else.
      const asked = DISPLAY_MODES.find((mode) => mode === params["mode"]);
      const listed = context.listed ?? ["inline"];
      return context.clicked && asked && listed.includes(asked) && asked !== context.mode
        ? [{ kind: "display-mode", id, mode: asked }]
        : [{ kind: "respond", id, result: { mode: context.mode } }];
    }
    case "ui/open-link": {
      const url = params["url"];
      if (typeof url !== "string" || !/^https?:\/\//i.test(url))
        return [{ kind: "reject", id, code: REFUSED, message: "Invalid URL" }];
      return [
        context.clicked
          ? { kind: "open-link", id, url }
          : {
              kind: "reject",
              id,
              code: REFUSED,
              message: "Opening a link needs a click in the app",
            },
      ];
    }
    case "tools/call": {
      const name = params["name"];
      const args = params["arguments"] ?? {};
      if (typeof name !== "string" || !name || !isJsonObject(args))
        return [{ kind: "reject", id, code: INVALID, message: "Invalid tool call" }];
      return [
        context.clicked
          ? { kind: "call-tool", id, name, arguments: args }
          : {
              kind: "reject",
              id,
              code: REFUSED,
              message: "Calling a tool needs a click in the app",
            },
      ];
    }
    case "ui/message": {
      const text = textOf(params);
      if (!context.clicked)
        return [{ kind: "reject", id, code: REFUSED, message: "Writing to Atlas needs a click" }];
      return [
        text === null
          ? { kind: "reject", id, code: INVALID, message: "Only words, up to 4000 characters" }
          : { kind: "offer", id, text },
      ];
    }
    case "ui/update-model-context": {
      if (!context.shares)
        return [{ kind: "reject", id, code: NOT_FOUND, message: `Unsupported method: ${method}` }];
      const text = textOf(params);
      return [
        text === null
          ? { kind: "reject", id, code: INVALID, message: "Only words, up to 4000 characters" }
          : { kind: "share", id, text },
      ];
    }
    default:
      return [{ kind: "reject", id, code: NOT_FOUND, message: `Unsupported method: ${method}` }];
  }
}
