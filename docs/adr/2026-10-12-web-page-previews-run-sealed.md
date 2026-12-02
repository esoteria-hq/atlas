# Web page previews run sealed

A web page Atlas made previews as a running page, not its source: main serves its bytes on an
`atlas-page:` address of its own (`src/main/sealed-pages.ts`) under a policy that allows the page's
inline scripts and styles but loads nothing from anywhere (no `connect-src`, `default-src
'none'`), and the side pane shows it in a frame sandboxed to `allow-scripts` alone, without
`allow-same-origin`, popups or top navigation. The main window's policy admits frames only from
`atlas-page:` and main stops any frame navigating elsewhere. The page runs, but it can't reach the
network, Atlas's window, its socket and token, or `window.atlas`.

This narrows `docs/adr/2026-10-10-the-screen-draws-in-the-main-window.md`'s "the renderer never
loads web content": the main window itself still never navigates or loads a stranger's page, and
the only web content is the rep's own result, sealed off. The rep asked to click through the
pages Atlas builds, which a source view can't give.

## Considered options

- **Show the source only** (as the Trail did). Rejected: the rep can't see what the page does.
- **A `srcdoc` frame.** Rejected: it inherits the main window's policy, which refuses inline
  scripts, and loosening that policy would loosen it for the whole window.
- **Open it in the rep's browser.** Kept as Download; a preview beside the chat is the ask.
