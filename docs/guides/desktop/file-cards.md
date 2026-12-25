# File cards and the side pane

File cards, the side pane, pictures, sharing, Docs, published cloud results and their previews. Moved from `desktop/AGENTS.md`.

Published cloud result sources use typed artifact.* methods for metadata, bounded byte
downloads, extracted text/Office previews and explicit deletion. Retained files appear on
the Trail and in their session's replies after their source chat is deleted or EC2 sleeps.
Image/video previews use local Blob URLs (the policy admits `blob:` for images and media) that
are revoked on close; a workbook (`.xlsx`, `.xls`) shows its sheet grid from `artifact.sheets`
(`SheetGrid.tsx`: a corner, lettered columns and numbered rows that stay put while scrolling,
numbers to the right, the page's `Tabs` along the foot when it has several sheets, a note when a
sheet was cut short), and if the engine can't read it, its PDF (a file the user sent or a card's
attachment has none, `OpenFile.noPdfCopy`: its words); another Office file shows the PDF
`artifact.preview` serves (its rendered preview, or the copy LibreOffice made when it was
published, or the pages the engine draws of it when first asked, waiting while the engine
answers `UNAVAILABLE`: still drawing), else its words: a deck's or
document's as a document page (`slideWords`: a heading per slide, its speaker notes) under one
`status` line saying the pages couldn't be drawn, with Retry preview. Words `artifact.text` cut
short (`FileWords.truncated`) say so, and a CSV cut mid-row leaves that row out. Preview reads use
`PREVIEW_READ` (`api/files.ts`): read once while open, so the window coming back into view keeps a
PDF's place and a recording's play. A PDF reads with a toolbar (the page, zoom from fitting the width,
`pdf-zoom.ts`) and fills the side pane; a CSV or TSV is the same grid as one sheet, its first row
row 1; code and plain text are numbered lines, and markdown is a document page with its headings' sizes (`TextViews.tsx`, `Markdown`'s `document` variant). Code
in a language Shiki knows (`code-colours.ts`: GitHub Light Default, its JavaScript regex engine,
eleven languages, imported the first time a code file opens so it is a chunk of its own) is
coloured as runs drawn as spans, never raw HTML; until it loads, if it fails, or for any other
language, the lines stay plain, and a line over 500 characters has half a second, then the rest of
it stays plain and the result isn't kept; a
picture fits where it shows and, pressed, opens in the picture viewer; a web page runs sealed
(`app/files/SealedPage.tsx`: main serves it on an `atlas-page:` address
through `window.atlas.pages`, `src/main/sealed-pages.ts`, in a frame sandboxed to scripts alone;
`docs/adr/2026-10-12-web-page-previews-run-sealed.md`). In the side pane a web page or a Canvas fills
it edge to edge, with no grey well, padding or frame around it (`SidePane.tsx` `FilePreview`); a
Canvas's Point at a part sits in the pane's top bar (`side-pane/pane-tools.ts`). While the pane
shows beside a chat, the keys beside each message (Atlas's and the user's) step aside, so the narrow
chat's words keep its width; the keys under an answer stay (`usePaneShowing`).

`docs/adr/2026-10-12-file-previews-open-in-a-side-pane-beside-the-chat.md`. An answer's
`MEDIA:` lines (`components/media-lines.ts`: whole lines outside fences of backticks or tildes; a
streaming last line waits until whole; each path spelled one way, `lib/cloud-path.ts`, as the
engine's `normal_path` spells published files' `source_path`) become file cards where they stand (`app/session/ReplyWords.tsx`,
`FileCards.tsx`), matched to the session's published files by `source_path`
(`api/session-files.ts`, `artifact.list {session_id}`, read again once an answer finishes and once
for a path not found yet). A path Atlas published more than once (it publishes a path again each
time it sends the file anew) is, on each answer's card, the version that answer made, else the
newest made before it (`namedFile`'s `CardsAnswer`); a card in an answer still going waits, saying
it is opening the file, for the list read since it showed, so it never opens the version before. A card shows its kind, name and size, "Plan" first for a deck's storyboard
(the published file's `storyboard`: "Plan · Deck · 33 KB"), Open preview (Hide while shown)
and Download; a Drive file (the published file's `drive_file`) also Open in {app} (Google Sheets, Docs or Slides; Excel,
Word or PowerPoint), which opens its link in the user's browser through
`window.atlas.links.openDriveFile`, which main refuses for any link not on the provider's own host
(Google's, or the user's OneDrive or SharePoint: `shared/drive-file-links.ts`), and never Save to
Drive; once Atlas found the Drive file removed (`drive_problem` `removed`) a line, "Removed from
your Drive" (or OneDrive), stands in place of Open in {app}; a path with no published file says it isn't available; a picture shows small and
opens when pressed in the picture viewer. Files a reply made that no line names get cards at its end, so none goes
missing: a stored reply by its id, a live one by the files it claimed as it finished
(`store/made-files.ts`, in the chat stores). Copy, Tab, routine results and page answers drop `MEDIA:` lines (`withoutMedia`).
A path on the user's Mac (`~/…` outside the home folder's own folders, `/Volumes/…`) that no published
file came from is a Mac file card (`MacFileCards.tsx`; a published one is the cloud computer's, such as
one in an old Project's moved folder, `~/Acme pilot/…`): main answers
`window.atlas.mac.file` (`anywhere.ts`'s `hereOnThisMac`, the chat reach and off-limits rules) with
its name, folder, kind and size, or null when it isn't on this computer, which the card says (a
file in a coding job's folder, `~/Atlas/coding-jobs/<job id>/repo/…`, shows its place in the job's
repository instead of that folder, on a message and on the job's card alike);
Open and Show in Finder are `window.atlas.mac.openFile` (`shell.openPath`, `shell.showItemInFolder`),
as the device line's `files.open` is, both only while Files is switched on here; a program or script
(`.app`, `.command`, `.sh`, installers, a runnable file) or a location file (`.webloc`,
`.inetloc`, `.fileloc`, `.afploc`, `.ftploc`, which open any address) is never opened in its app,
only shown.
The side pane (`app/side-pane/SidePane.tsx`, state in `store/side-pane.ts` per session, in
memory) sits beside the messages in `SessionPage`: one item at a time (a file or the Screen), a switcher of what the user
opened in the session, Download, Save to Drive (for a Drive file Open in {app}, or the removed
line, read from the file's `artifact.get`), Expand (the pane takes the page, the chat hidden)
and Close. Its body is the Trail's `FileBody`. When an answer finishes here, its newest file other
than a picture is offered to the pane, which takes it only while empty and not closed by the user
in that session; and a file it sent that is a newer version of the one the pane shows (the same
name, as Atlas writes a file again under its name: a deck's storyboard, then the finished deck)
takes the pane's place and the switcher's line (`follow`). A card pressed always shows its own
version, an older one included.

A picture never opens in the pane (developer, 2026-11-04): wherever it is pressed
(a chat's picture, a sent one, a card's file, a Mac picture, a result card's file, a document's
files, a row on What Atlas did) it opens in the picture viewer (`app/files/PictureViewer.tsx`):
large in the middle of the window over the dimmed app, its caption (its name) under it, Download
and Close at the top, the zoom bar, and ‹ › to the other pictures of the place it was pressed in.
`app/files/viewed-pictures.ts` says which files are pictures (`isPictureNamed`: one the app draws,
or a HEIC, HEIF or TIFF the engine draws) and reads one by its pane id (`viewedPicture`: a drawn
one through `filePicture`, its Download the file's own bytes). What Atlas did opens a picture's
row in the viewer over the page, never beside the list.
The user drags the line between chat and pane (`PaneDivider.tsx`, or its arrow keys) to size it,
one width for every session kept on this computer (`atlas.sidePane.width`), never narrower than
360px or leaving the chat less. At 900px and below the pane takes the chat's place, with Back to chat (the rail keeps its own
fold and menu). A reopened session starts with the pane closed; its cards come from stored words
and published files, and opening one never wakes the cloud computer.

A card's and the pane's keys also have Share (a file Atlas made and kept): `SharePanel.tsx` under
the preview, the shares open now with Copy link and Revoke, and Share with people or a link that
ends (`share.create`, `share.list`, `share.revoke`). On an Atlas nobody else can reach
(`share.list`'s `reachable` false: a self-hosted one) it shows only `Links need Atlas to be
reachable from the internet.` and Download instead. Which file's panel is open is one atom,
`store/sharing.ts`'s `$sharingNext`, for the card's key, the pane's and What Atlas did's alike.

A Doc's card (kind `doc`, `<title>.doc.md`, its word "Doc") opens in the pane as
`files/DocPane.tsx` (`docs/adr/2026-11-02-docs-are-edited-by-the-user-and-atlas-in-versions.md`):
`doc.get`'s newest version drawn as a page (`Markdown` document variant), read again every
`FOLLOW_MS` while not being edited; Edit turns it into its Markdown in a box, Save calls `doc.save`
from the version it was opened at, and a refused save keeps the user's words with "Open its
newest version". Download saves the newest version's Markdown.
A Canvas with live sources (`docs/adr/2026-11-02-live-canvas-sources-only-read.md`) shows "Updated
<time>" and Refresh above its frame (`files/canvas-live.tsx`): `canvas.refresh` reads its connector
sources once as it opens and again on Refresh (presses at least 2 s apart), and the newest values
(the read's, or a routine slot's arriving with `canvas.get`) go to the frame as `{atlasCanvas:
{kind: "sources"}}`, again as it loads; the kit's `useSource` draws them (`canvas/kit/live-store.ts`,
fed by the runtime only). The pictures the Canvas keeps (`canvas.get`'s `images`, each read with
`canvas.image` once per digest) go to the frame the same way as `data:` addresses (`{kind:
"pictures"}`, only `data:image/…` kept), where the kit's `Image src="asset:<name>"` shows them and
its words until then. Download PDF's page carries both inline (`ShownCanvas.sources`, `pictures`).
A Canvas's card (kind `canvas`, `files/download.ts`'s `isCanvas`) opens in the pane as
`CanvasFrame.tsx`: `canvas.get`'s newest version, read again every `FOLLOW_MS` so a follow-up's or
a routine's rewrite replaces it, drawn by the kit's runtime (`src/canvas/`, `bun run canvas:build`)
in an `allow-scripts` frame whose page `window.atlas.canvases.serve` gives (main's sealed
atlas-page:, `main/canvas-frames.ts`; on the website the engine's `/canvases/<file id>`). The
frame says only two things back (`canvas/kit/host.ts`'s `HostMessage`, read by
`files/canvas-host.ts`'s `frameSaid`, from that frame alone): a reply button's words, which
`SessionPage` sends as the user's next message (or a toast says they can't go now), and the part
picked under Point at a part, which rides the next message as `canvas_selection` (the Composer's
chip). A reply goes only from the user's own click in the frame (the window activated while the
frame holds focus), at most one every six seconds (longer than a click's 5 s activation lasts, so
one click sends one), and a pick only while Point at a part is on, so a Canvas's code can't speak
for the user. Download is Download PDF (`window.atlas.canvases.savePdf`, `main/canvas-pdf.ts`: the
page printed in a hidden sandboxed window, which closes and fails the save if it hasn't printed in
30 seconds); the website has no `savePdf`, so it offers no Download for a Canvas
(`downloadWords`). A Canvas has no Save to Drive.
A Canvas shows the moment its card opens (the user, 2026-11-08: the preview took a second,
longest the first time). `files/kept-canvas-frames.tsx` keeps Canvas frames drawn out of sight in
`KeptCanvasFrames` (in the window but unseen and `inert`, frames layered over one another at the
size the pane last had, as Chromium draws no frame outside the window): a chat's card asks for its
Canvas ahead (`useCanvasAhead`), the newest `MOST_KEPT` by when their files were made once a
chat's cards settle (`SETTLE_MS`), and one the pointer or focus comes to at once; drawing ahead
reads the file and the Canvas into the queries the pane reads. The pane shows a kept frame in its
first render (`CanvasFrames.drawn`), moved in with `moveBefore`, which keeps its page (an iframe
moved any other way loads again), and back out when it closes, kept `KEEP_MS` for the pane to
show it again; one Canvas has one frame, a newer version's taking its place. A frame not drawn
yet shows a page's outline until it loads.

GitHubRepositories selects repositories after connection. Published Trail sources preview bounded
Office text and original image/PDF/video without cloud wake; downloads still pass through main.

Published file metadata exposes verification outcomes;
`artifact.preview` supplies retained Office PDF chunks and `artifact.sheets` a workbook's sheets,
both without waking the cloud computer.
