// MCP App cards in a chat (docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md).
import type { McpAppShown } from "../../api/asked-cards";
import { ViewInChat } from "../views/ViewCard";

export { MOST_CALLS_PER_CLICK } from "../views/view-keeper";

export function McpAppInChat({ shown }: { shown: McpAppShown }) {
  return <ViewInChat shown={shown} />;
}
