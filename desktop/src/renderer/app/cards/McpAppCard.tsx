// MCP App cards in a chat
// (docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md): the view a
// custom or hosted MCP step answered with, under that reply's words. Main
// serves its page sealed, opened to just the https origins it declared; the frame's sandbox lets
// its scripts run without Atlas's window, socket or `window.atlas`; and what it says comes only
// from this frame (`mcp-app-host.ts`). Its tool calls go to the engine, which runs a read of its
// connection after the user's click and refuses anything else; one call runs at a time, and one
// click gives the view a few (MOST_CALLS_PER_CLICK). It is one of the reply's asked cards
// (`AskedCards.tsx`), with the page it shows; the card itself is `app/views/ViewCard.tsx`.
import type { McpAppShown } from "../../api/asked-cards";
import { ViewInChat } from "../views/ViewCard";

export { MOST_CALLS_PER_CLICK } from "../views/view-keeper";

export function McpAppInChat({ shown, fromHelper }: { shown: McpAppShown; fromHelper?: boolean }) {
  return <ViewInChat shown={shown} {...(fromHelper !== undefined ? { fromHelper } : {})} />;
}
