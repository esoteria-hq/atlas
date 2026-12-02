# Canvases

WriteCanvas and its siblings, a Canvas's routine data and its pictures. Moved from `atlas/tools/AGENTS.md`.

- `canvases.py`: `WriteCanvas` (a whole `.canvas.tsx` module of Atlas's kit, new or replacing a
  Canvas by `canvas_id`), `EditCanvas` (exact `old_string`/`new_string` patches, all or none,
  on the draft when the last write didn't compile, else the current source), `ReadCanvas` and
  `ListCanvases` (title `query`; each entry's `sharing` is `file_shares.sharing_of`: private,
  named people or a link). Writing compiles on the server (`integrations.canvas_compiler`, Node
  and a pinned TypeScript, docs/adr/2026-10-31-canvases-compile-on-the-server.md); a module that
  fails comes back with each error's line, column and a `near` excerpt (`>` marks the line), and
  keeps the last version showing. One that compiles is a new version and a published file of
  kind `canvas`, which the chat shows as its card with no `MEDIA:` line (the result's `card`
  note). A routine run rewrites its own Canvas. The compiler refuses imports other than
  `atlas/canvas`, a network global (`fetch`, `window.fetch`, not `row.fetch`) and a colour
  written where paint goes (a `color`/`fill`/`background`… value), not data that looks like one.
  A leading `atlas-canvas-sources` block that breaks a rule (`atlas.tools.canvas_sources`) is refused as
  a compile error on line 1, before the compiler runs.

- `canvas_data.py`: `SetCanvasData` fills one routine slot a Canvas declares, in place (Grok
  Bot's SetPageData): the Canvas keeps its version; a slot it doesn't declare, a value of another
  shape than the slot's snapshot (`canvas_sources.same_shape`) or over 64 KB is refused with
  nothing written. A routine refreshing a Canvas's figures uses it instead of a rewrite. A value
  is kept with the source's declaration (`canvas_sources.declaration`): a later version that
  changes a source draws its new snapshot until the source is read or set again.

- `canvas_images.py`: `SaveCanvasImage` copies a picture into a Canvas's own store
  (`store.canvas_images`), as Grok Bot's WriteCanvasAsset: from the file shape or inline base64,
  PNG/JPEG/WebP/GIF by its first bytes, at most 5 MB (1 MB inline), 20 and 8 MB in all to a
  Canvas, since a shared page carries every picture inline (the same name replaces); its
  `asset:<name>` is what the kit's `Image` takes.
