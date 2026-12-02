# Live Canvas sources only read, with the user's own connections

Amends `docs/adr/2026-10-29-canvases-use-our-own-kit.md`, which left "live data fetched each time a
Canvas opens" for later.

A Canvas may declare live sources in a leading `/* atlas-canvas-sources {json} */` block, as Grok
Bot's canvas declares its own: at most 8, each an id, a kind and a snapshot (its value until one
comes, at most 64 KB). A "connector" source names one of Atlas's tools and its arguments (at most
8 KB); a "routine" source is a slot a routine fills with `canvas_set_data`. When the Canvas opens
in the side pane, and on Refresh (presses at least 2 s apart, and the engine reads one Canvas at
most every 2 s), the engine runs each connector source and keeps the answer, which the pane hands
to the sealed frame.

A source runs outside any run, with nobody's words to judge, so it may only read:

- its tool must be one of Atlas's own, configured here, working through one of the user's
  connections (`needs` an `Account`), a read on its Connectors page
  (the row its tool declares, `registry.row_of`), and never one that can change something
  (`tool_effects.changes_something`), makes or saves something (`Effects.acts`, so a draft), or, as
  the tool was registered, makes a file or spends credits per call (`registry.makes_file`,
  `registry.spends_credits`: Figma's export; the paid research reads of LinkedIn, TikTok, YouTube
  transcripts, official X, Xquik and Reddit), or is checked as it runs for what it does on a page
  (`auto_review_calls.REVIEWED_AS_THEY_RUN`: `sign_in_code` types a code): checked when the Canvas
  is written and again before each read;
- it runs with the user's own connections through the registry, like any read the model makes, and
  its answer is kept, at most 64 KB, its last value kept when a read fails, with why, each with
  the source's declaration: a version that changes a source's kind, tool, arguments or snapshot
  draws the new snapshot until it is read or set again, so an old value never meets a new shape;
- a shared Canvas, and the website's frame, carry the values last kept and read nothing: a share's
  viewer never reads the owner's connections.

## Considered options

- **Any tool, as the model may call it:** a write would run on every open with no one to approve it.
- **Sources read by a routine only:** no Canvas would be live when opened, which is what the
  developer asked for.
- **Shares read with the owner's connections, as Grok Bot's published pages do:** a link would
  show the owner's live CRM to whoever holds it.

## Consequences

- A tool's reading can cost provider calls each time a Canvas with sources opens.
- A Canvas written before this decision declares no sources and behaves as before.
