# Published files, Canvases and shares

The `artifact` reads, a published file's Drive file, its listings, live Canvas sources and shares. Moved from `atlas/api/AGENTS.md`.

Published cloud results use typed artifact.publish/list/get/read/text/delete contracts.
Metadata and bounded byte/text reads are Profile-owned and never wake EC2. Publishing
checks the task's current execution epoch and the source file digest; retained results
survive session deletion and require explicit deletion. Office previews expose extracted
words/cells/slides as data, with archive expansion bounded; image/video previews use local
bytes, and HTML remains source text.

A published file with a Drive file is read as that Drive file is now, with the user's edits
(`drive_reads.py` over `connections.drive_reading`): `artifact.sheets` a Google Sheet's cells
through the Sheets API or an Excel workbook's from OneDrive, cut to the same grid;
`artifact.preview` its pages (Drive's PDF export; Graph's `format=pdf`; else the pages Atlas
made: its rendered preview, its PDF copy, or for a Word, PowerPoint or Excel file with neither
(not OpenDocument, which the worker refuses), the pages the document worker draws of it then,
kept as its rendered preview beside any checks it has (`office_pages.py`: one drawing per file at
a time, shielded from the read that started it, its file read and its pages kept off the event
loop; a read waits what is left of 25 seconds, under the desktop's 30, counting a Drive export
first, then answers `UNAVAILABLE`, the pages still being drawn; a file the worker drew no pages
of isn't drawn again while the engine runs, and one whose drawing failed waits a minute); `artifact.read` the
Office file (a Google file exported as `.xlsx`, `.docx` or `.pptx`; the OneDrive file's content),
whose `size` and `digest` are that content's, and whose `name` is what Download saves it as (a
Google file's export's: `territory.xls` comes as `territory.xlsx`). Each answers `drive_state`: `current`, or the
version Atlas made, `stale` (no connection to that account, one needing reconnecting, a provider
error) or `removed` (trashed, in the recycle bin, gone: checked first, by `DriveFiles.live`).
Removed is recorded (`drive_files.removed_at`, cleared when the file is found again) and is the
published file's `drive_problem` `removed`, so the card stops offering Open in {app}. A chunked
read takes every chunk from what its first chunk read (`RpcConnection.views`, dropped at the last
chunk), never reading the drive again mid-download; nothing else is kept. Download's read, for any
caller, is `drive_reading.office_file` (its name, type, bytes and state).

Every listing of a published file (`artifact.list`/`get`, a card's `files` in `execution.get` and
`execution.list`) is `artifacts.view`, with its `drive_file`, `drive_problem` and `storyboard` (a
deck's plan, which its chat card labels "Plan" and Documents never lists); Documents lists a
file document by its `file_id`, which the reader opens with `artifact.get`. The desktop's own
`artifact.save_to_drive` places a spreadsheet, document or deck that isn't a Drive file yet (its
placing failed, and the user since connected or reconnected) as a Drive file, as the publish step
and the save card's `UploadFile` do (`drive_placing.unplaced`, `place_noted`); any
other file is uploaded as a copy.

## Canvases and shares

Live sources (`docs/adr/2026-11-02-live-canvas-sources-only-read.md`): `atlas.tools.canvas_sources`
reads and checks a Canvas's leading `atlas-canvas-sources` block (8 sources, ids, kinds, 8 KB
arguments, 64 KB snapshots, connector tools that only read), which `canvas_write` refuses as a
compile error on line 1. `canvas.get` answers each declared source's kept value, else its snapshot
(`as_of` null), and why its last read failed (`canvas_live.views`, `store.canvas_values`);
`canvas.refresh` runs the connector sources through the registry with the user's connections,
outside any run, all at once, at most every `canvas_live.REFRESH_EVERY` s per Canvas, each read
checked as a live read again first. The website's and a share's Canvas page carry the kept values
and the Canvas's pictures as `data:` addresses (`canvas_pages.kept`) and read nothing.
`canvas.get` lists the pictures a Canvas keeps (name, type, digest) and `canvas.image` answers
one as base64, for the side pane to hand its frame.
Docs (`docs.py`, `contracts/docs.py`): `doc.get` answers the Doc any of its files names at its
newest version; `doc.save` keeps the user's edit as its next version (`by: user`), or, when
another version landed since the one named, answers `refused` and the Doc as it is, nothing
written (`docs/adr/2026-11-02-docs-are-edited-by-the-user-and-atlas-in-versions.md`).
A Canvas is a published file of kind `canvas` (`*.canvas.tsx`) per version
(`atlas.store.canvases`; the tools are `atlas/tools/canvases.py`). `canvas.get` (`canvases.py`)
takes any of its versions' `file_id` and answers its newest version's compiled module, which the
desktop draws in a sealed frame; the website frames `GET /canvases/<file id>?theme=` instead
(`canvas_pages.py`, behind the user's token as every engine path is), the version that file is,
under a policy of its own (`canvas_pages.drawn`): `sandbox allow-scripts`, `default-src 'none'`,
nothing loaded, scripts and styles only by a nonce made for that answer (the page's two scripts
carry it, and the runtime gives it to the style it adds), `webrtc 'block'`, `frame-ancestors 'self'`. That policy is the seal; the compiler's refusal of
network names, `location` and `eval` (`desktop/canvas/compile.mjs`) is a lint that catches an
honest mistake, not a boundary. A message about a picked part of a Canvas carries
`PromptSubmitParams.canvas_selection`, which `canvas_selections.as_selected` adds to the model's
words as a quoted `<canvas_selection>` block, never as instructions.

`share.create`, `share.list` and `share.revoke` (`shares.py`) are the user's Share button. A share
is of a file, or of the Canvas a file is a version of (`file_shares.target_of`), which then opens
at its newest version and is listed on every version's card. `atlas.store.file_shares` owns the
rules for the button and the `ShareFile` tool alike: named people (emails), or a link that ends
within `MOST_DAYS` (a link that never ends is refused, `Refused`). `GET /shared/<link>` goes
without a token (`auth.py` and the gateway's `sign_in_return.is_share`); the gateway names in
`x-atlas-viewer` the email the website's sign-in proved, dropping any copy a client sent. A link
opens for anyone holding it; a people share answers 401 with a sign-in link to nobody signed in
and 403 to someone else; a revoked or ended share answers 404, as does a file gone from disk. A
shared file's page offers Download, its kept file opened once without following a link
(`O_NOFOLLOW`) and streamed in chunks. A shared Canvas's page only frames `/shared/<link>?drawn=1`,
the sealed page above, under `frame-src 'self'`: a Canvas that navigates its frame can't take the
viewer to another site. `?drawn=1` asked for other than as a frame (`Sec-Fetch-Dest: iframe`)
answers the framing page, since opened at top level the sealed page could navigate its own window.
The link is never logged. A link starts with the server's public address, the host Caddy named
(`RpcConnection.public_address`), never the address a self-hosted Atlas's app reaches its engine
at: with no public address, `share.create` refuses (`Links need Atlas to be reachable from the
internet.`) and `share.list` answers `reachable: false` with no shares, so no link opening only
on the user's computer, and naming its login, is handed out.
