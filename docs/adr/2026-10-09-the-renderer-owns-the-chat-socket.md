# The renderer owns the chat socket

The orb's React renderer opens the engine's `/ws` WebSocket itself, with the rep's token as its
`atlas-bearer.<token>` subprotocol, instead of reaching the engine only through `window.atlas` as
everything else in the renderer does. Chat is one authenticated JSON-RPC socket carrying every
method, event and replay, as in Hermes's desktop; the page's origin is `file://`, so REST calls
from it would need CORS on the engine and a second auth path, and relaying every frame through
main would put a second copy of the client's reconnect and replay logic in main. The cost is that
the token sits in the renderer. Its exposure is bounded: the CSP allows nothing beyond `'self'`
but `ws:` and `wss:`, the main window never navigates (links open in the rep's browser), and
replies render no raw HTML and no images. Main still reads `~/.atlas/client.json` and hands the
renderer the server and token through `window.atlas.connection()`. In the
website the page never holds the key: it rides a cookie
(`docs/adr/2026-10-17-the-website-keeps-its-key-in-a-cookie.md`).

Amended 2026-11-11 (`.scratch/state-machines/issues/20-one-connection-source.md`): the window
also reports its socket's state to main (`window.atlas.reach.report`: connecting, open,
reconnecting, not set up, closed), and main tells it back the one connection state it keeps
(`shared/reach.ts`). Only those states cross, never a frame. Main counts it
with Compose's own socket and every sign-in check, so the window's banner and the tray read one
state and can't disagree, as Grok Bot's windows read one stream from its coordinator process
(`~/code/grok-re/static/extracted/dist/node-agent-coordinator/main.cjs`). The socket, its
reconnects and its replay stay the window's.
