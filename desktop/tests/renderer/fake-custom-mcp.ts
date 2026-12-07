// The fake engine's custom MCP connections, as a profile with none answers them: nothing listed,
// no preset, and a setup or change refused, since no test scripts one.
import type { FakeEngine } from "./fake-engine";

type McpMethod =
  | "mcp.update"
  | "mcp.refresh"
  | "mcp.remove"
  | "mcp.list"
  | "mcp.catalog"
  | "mcp.start"
  | "mcp.status"
  | "mcp.connect"
  | "mcp.cancel";

export const MCP_HANDLERS: Pick<FakeEngine["handlers"], McpMethod> = {
  "mcp.update": (_, { refuse }) => refuse({ code: -32602, message: "No MCP scripted" }),
  "mcp.refresh": (_, { refuse }) => refuse({ code: -32602, message: "No MCP scripted" }),
  "mcp.remove": (_, { answer }) => answer({}),
  "mcp.list": (_, { answer }) => answer({ connections: [] }),
  "mcp.catalog": (_, { answer }) => answer({ presets: [] }),
  "mcp.start": (_, { refuse }) => refuse({ code: -32602, message: "No MCP scripted" }),
  "mcp.status": (_, { refuse }) => refuse({ code: -32602, message: "No setup scripted" }),
  "mcp.connect": (_, { refuse }) => refuse({ code: -32602, message: "No setup scripted" }),
  "mcp.cancel": (_, { answer }) => answer({}),
};
