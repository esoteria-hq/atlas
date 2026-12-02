# Compose runs from main, on its own socket

A Compose press is heard, listened to, captured and typed in by the desktop's main process (the
helper, the capsule, the clipboard and Tab are all main's), so main sends the press to the engine
itself, over a second `/ws` connection of its own (`src/main/compose/engine.ts`), rather than
handing it to the main window's renderer, which owns the chat socket
(`docs/adr/2026-10-09-the-renderer-owns-the-chat-socket.md`). Relaying through the renderer would
make every press depend on a window that is usually hidden and whose page may be reloading, and
would split one press across two processes. Main runs the same `EngineClient` the renderer does,
moved to `src/shared/`, so there is no second copy of the reconnect and replay logic; the token
it holds was main's already. The cost is a second connection per computer.
