// What Atlas's window answers a view's frame (an MCP App card's), as Grok Bot's host does (its
// renderer's MCP App host): the MCP Apps messages, JSON-RPC 2.0 over postMessage. The view starts
// (`ui/initialize`, told the whole host context), is told the tool's input and answer once it says
// it is ready, reports its height, and may open a link, call a tool, ask for another display
// mode or put words in the box only right after the user's click in it; the engine then decides
// whether a call runs (`mcp_app.call_tool`). A past view (an older one of its kind) gets none of
// those. Anything else is refused, and an unknown notification is ignored.
import type { JsonValue, McpAppCard } from "../../../contract/generated";
import { isRecord } from "../../../shared/narrow";
import { DISPLAY_MODES, type DisplayMode, hostContext, type ViewBox } from "../views/host-context";
import { OUT_OF_DATE } from "../views/view-words";

type JsonObject = { [key: string]: JsonValue };

/** Whether a frame's message part is plain JSON: a structured clone may also carry dates, maps,
 * `undefined` or cycles, none of which the engine takes. */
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

/** The MCP Apps protocol Atlas's host speaks (Grok Bot's). */
export const PROTOCOL_VERSION = "2026-01-26";
/** The most words a view may put in the box or share at once (S33). */
export const MOST_OFFERED = 4_000;
/** A height no real view reports; anything over it is read as this. */
const TALLEST_SAID = 20_000;

type RpcId = string | number;
type Json = Record<string, unknown>;

export type HostAction =
  | { kind: "respond"; id: RpcId; result: Json }
  | { kind: "reject"; id: RpcId; code: number; message: string }
  | { kind: "notify"; method: string; params: Json }
  /** The view said how tall its content is (unclamped; the slot decides). */
  | { kind: "resize"; height: number }
  /** The view listed the modes it can be shown in (`appCapabilities.availableDisplayModes`). */
  | { kind: "listed"; modes: DisplayMode[] }
  /** The view said it is ready. */
  | { kind: "initialized" }
  | { kind: "open-link"; id: RpcId; url: string }
  | { kind: "call-tool"; id: RpcId; name: string; arguments: JsonObject }
  /** The view asked, after a click, for a mode it listed (S29); the keeper answers. */
  | { kind: "display-mode"; id: RpcId; mode: DisplayMode }
  /** The view asked, after a click, to put words in the box, unsent (S33); the keeper answers. */
  | { kind: "offer"; id: RpcId; text: string }
  /** The view shared words for Atlas's next message (S33, views ask 32, not yet on the list). */
  | { kind: "share"; id: RpcId; text: string }
  /** The view answered the host's own request `id` (its teardown). */
  | { kind: "answered"; id: RpcId };

export interface HostContext {
  card: Pick<McpAppCard, "tool_input" | "tool_result">;
  /** The user clicked in the frame just now (its window's activation, the frame focused). */
  clicked: boolean;
  version: string;
  /** The mode the view is in now. */
  mode: DisplayMode;
  /** The view's slot, as the window measures it now. */
  box: ViewBox;
  /** The theme's variables, when the caller read them already (tests); else read now. */
  variables?: Record<string, string>;
  /** The modes the view listed when it started; none listed means inline only. */
  listed?: readonly DisplayMode[];
  /** An older view of its kind: shown as it was, and refused everything that acts. */
  past?: boolean;
  /** The engine passes on what a view shares (`view_context`, views ask 32). Absent today. */
  shares?: boolean;
}

const NOT_FOUND = -32601;
const INVALID = -32602;
const REFUSED = -32000;

/** What the window does for one message from the frame; nothing for one it doesn't know. */
export function answer(message: unknown, context: HostContext): HostAction[] {
  if (!isRecord(message) || message["jsonrpc"] !== "2.0") return [];
  const { id, method, params } = message;
  const hasId = typeof id === "string" || typeof id === "number";
  if (typeof method !== "string")
    return hasId && ("result" in message || "error" in message) ? [{ kind: "answered", id }] : [];
  const given = isRecord(params) ? params : {};
  if (!hasId) return notified(method, given, context);
  return requested(id, method, given, context);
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
        // The server's CallToolResult as it sent it: its content, structured content and _meta.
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
  return [];
}

/** The modes a view listed, those Atlas knows; none listed means inline only (S29, S35). */
export function listedModes(params: Json): DisplayMode[] {
  const capabilities = params["appCapabilities"];
  const listed = isRecord(capabilities) ? capabilities["availableDisplayModes"] : undefined;
  const known = Array.isArray(listed) ? DISPLAY_MODES.filter((mode) => listed.includes(mode)) : [];
  return known.length > 0 ? known : ["inline"];
}

/** The words of a `ui/message` or `ui/update-model-context`: text blocks only, joined, 1 to
 * MOST_OFFERED characters, else null. */
function textOf(params: Json): string | null {
  const content = params["content"];
  if (!Array.isArray(content) || content.length === 0) return null;
  const texts: string[] = [];
  for (const block of content) {
    if (!isRecord(block) || block["type"] !== "text" || typeof block["text"] !== "string")
      return null;
    texts.push(block["text"]);
  }
  const text = texts.join("\n").trim();
  return text.length > 0 && text.length <= MOST_OFFERED ? text : null;
}

/** What a request that acts may not do from a past view, or without a click. */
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
            // What is built: links, the server's tools, and words into the box (S33). Shared
            // context only once the engine can pass it on (views ask 32).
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
