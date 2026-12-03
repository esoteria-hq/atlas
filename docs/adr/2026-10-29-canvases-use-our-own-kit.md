# Canvases use our own kit

Status: accepted.

A Canvas (a report, memo or dashboard shown beside the chat) is one file that uses only Atlas's own
kit of about 60 blocks: page and text, lists, tables, headline numbers, charts, calendars, diagrams,
view-only controls, links and images, theme, a reply button, and live-data hooks for later. The engine type-checks and compiles each
Canvas, sends errors back to the model, and keeps showing the last working version.

## Considered options

- **Ship a ready-made kit served as a minified bundle with no licence.** The desktop app would
  ship it to every user. Rejected on 2026-10-29: Atlas ships no code it has no licence for.

## Consequences

- A Canvas stays current when Atlas rewrites it, when the user asks or a routine runs. Live data
  fetched each time a Canvas opens is left for later (since built:
  `docs/adr/2026-11-02-live-canvas-sources-only-read.md`).
- A Canvas is private until the user shares it with the Share button.
