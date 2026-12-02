# Canvases use our own kit, built to Grok Bot's kit design

Status: accepted.

A Canvas (a report, memo or dashboard shown beside the chat) is one file that uses only Atlas's own
kit of about 60 blocks: page and text, lists, tables, headline numbers, charts, calendars, diagrams,
view-only controls, links and images, theme, a reply button, and live-data hooks for later. The
blocks, their settings and the design rules follow Grok Bot's Pages kit as recorded in PR #166, so
the model writes a Canvas the way Grok Bot writes a Page. The engine type-checks and compiles each
Canvas, sends errors back to the model, and keeps showing the last working version.

## Considered options

- **Ship Grok Bot's kit itself.** It is Cursor's canvas kit, served from Cursor as a minified bundle
  with no licence, and the desktop app would ship it to every user. Rejected on 2026-10-29: copying
  the design is fine, copying the code is not.

## Consequences

- A Canvas stays current when Atlas rewrites it, when the user asks or a routine runs. Live data
  fetched each time a Canvas opens is left for later (since built:
  `docs/adr/2026-11-02-live-canvas-sources-only-read.md`).
- A Canvas is private until the user shares it with the Share button.
