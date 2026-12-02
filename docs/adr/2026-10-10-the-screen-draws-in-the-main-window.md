# The Screen draws in the main window

The Screen, the rep's cloud computer live beside the orb, draws in the main window's renderer:
noVNC paints the cloud computer's pixels onto a canvas from the engine's `/screen` socket, which
the renderer opens itself with the rep's token as its `atlas-bearer.<token>` subprotocol, as it
opens `/ws` (`docs/adr/2026-10-09-the-renderer-owns-the-chat-socket.md`). Browser cards show a
picture of the page they would send from, a JPEG the engine hands over `/ws` and the renderer
shows as a `data:` image. That ADR bounded the token's exposure partly by "replies render no raw
HTML and no images". This narrows that line rather than reversing it: the renderer now shows
pixels, but still never loads web content, runs anything a page sent or navigates. A frame is
image data noVNC decodes (its JPEG rectangles as `data:` images, which the CSP already allows),
and a card's picture comes from Atlas's own cloud computer, never from a page's own image URLs.
What the rep sees of a page is a picture of it, not the page.

## Considered options

- **A separate view without the preload** (an Electron `WebContentsView` holding the Screen, so
  it has no `window.atlas` and no token). Rejected: a second surface to size, open and close in
  step with the orb, and keep reconnecting, for no gain. Nothing in the Screen runs code from the
  page, so there is nothing for the separation to keep away from the token.
- **The page itself in an embedded view**, as a vendor's live-view link would be. Rejected: that
  loads a stranger's page into the app, which is exactly what the main window never does.
