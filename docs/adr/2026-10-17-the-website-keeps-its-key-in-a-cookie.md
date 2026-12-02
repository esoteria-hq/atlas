# The website is served from the server, with its key in a cookie

The website lives at `atlas.esoteria.ai`, the server's own address, served by the server beside
the engine; `esoteria.ai` holds only the marketing pages and links there. Sharing one address means
the website's calls and sockets reach the gateway with no cross-site rules, and it is always the
server's own version, so it skips the desktop's version check. Its Device key is a secure,
HTTP-only cookie the page's code can't read, rather than a token handed to the renderer as the
desktop's is (`docs/adr/2026-10-09-the-renderer-owns-the-chat-socket.md`): a browser page runs
beside other sites and extensions, which the desktop's sealed window does not. Because a browser
sends the cookie with any request to that address, the gateway accepts a cookie only with an
`Origin` of `https://atlas.esoteria.ai`. The renderer's boundary is unchanged: in the website,
`window.atlas` is a web implementation in which what needs the rep's own computer says so.

## Considered Options

- **Everything at `esoteria.ai`, as Town does**: the marketing host would have to carry or pass
  through the app's traffic, tying marketing changes to the server.
- **A separate host for the website**: the engine would need CORS and its pages would drift from
  the server's release.
