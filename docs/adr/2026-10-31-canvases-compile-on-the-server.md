# Canvases compile on the server

Status: accepted.

The engine type-checks and compiles each Canvas on the server it runs on, with Node and a pinned
TypeScript compiler beside it: Ubuntu's `nodejs` package, installed when the server is set up, and
the compiler script, the kit's sources and the desktop's pinned TypeScript, which a release carries
under `canvas/` as it carries the website's build. The engine keeps one compiler process warm and
sends it each write. The check runs in strict mode against the kit's own sources, with the DOM's
types for a custom visual; the compiler refuses any import but the kit, any name of a way out of
the page (`fetch`, `WebSocket`, `RTCPeerConnection`, `location`…) or of making code from text
(`eval`, `Function`), and any colour written into the source. That refusal is a lint: it catches
an honest mistake with its line and column, and a Canvas written to get past it can. The sealed
frame's policy is the seal: it loads nothing from anywhere, blocks WebRTC (`webrtc 'block'`, which
`connect-src` doesn't govern), and the frame it is drawn in may hold only the page's own site, so
a Canvas reaches no network and can't take its viewer elsewhere.

A prototype on 2026-10-31 (ticket 15) measured, on a MacBook: a cold compile in about 0.8 s, a warm
one in about 80 ms, Node holding about 115 MB once TypeScript is loaded, and errors coming back
with line and column.

## Considered options

- **The cloud computer.** It already has Node, so the server would need nothing new. Rejected on
  2026-10-31: the computer sleeps after 15 idle minutes, so a write could wait for it to wake, a
  routine refreshing a Canvas every Monday would wake it each time, and a user without one could
  make no Canvas.

## Consequences

- The server gains Node (about 40 MB) and each release about 13 MB under `canvas/`.
- The engine's tests need Node too, as the desktop's already do.
- The compiler's heap is capped at 512 MB. A Canvas it dies on is sent once more to a fresh
  process; one that takes longer than a minute is refused, not sent again.
