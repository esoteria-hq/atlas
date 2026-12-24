# Published files, Docs and Drive files

Files Atlas makes: SearchPublishedFiles, Docs, PublishFile, spreadsheets, documents and decks as Drive files, follow-up changes to them, and a published file's handle. Moved from `atlas/tools/AGENTS.md`.

`ShareFile` shares a file Atlas made: `atlas/tools/file_shares.py` says how. Where no gateway
serves the profile (`config.routed_name` is None: a self-hosted Atlas), its call is refused before
any card (`file_shares.refusal`, in the action decision's first rules): a link would open for
nobody else, so the model offers the file itself, attached to a draft or downloaded by the user.

- `made_files.py`: `SearchPublishedFiles` lists the files Atlas made in any of the user's chats or routine
  runs (`published_files.made_in_chats`, `made_by_routines`), newest first, by a case-blind
  name match: name, kind, size, where and when it was made, and its `published_id`. Equal
  timestamps use retained publication order across chats and routines; newest same-name
  versions use that order too. A task's
  work folder holds only its own files, so a file from another chat is reached by that id
  (every file tool, `CopyToCloudComputer`'s `from`). A read of Atlas's own record, in `_CHAT` beside
  `SearchPastChats`.

- `docs.py`: `WriteDoc`, `ReadDoc`, `ListDocs`: a Doc is Markdown the user and Atlas both edit
  (`docs/adr/2026-11-02-docs-are-edited-by-the-user-and-atlas-in-versions.md`). A write publishes
  `<title>.doc.md` (kind `doc`, which only `WriteDoc` gives: `publish(doc=True)`) as its card;
  an update needs the version `ReadDoc` answered and is refused when the user saved since
  (`store.docs.Moved`). Every save, Atlas's or the user's, rewrites each of the Doc's files to
  its newest version (`store.docs.carry_to_files`), so a card shared, attached or saved to Drive
  sends the Doc as it is now.

- `draw_picture.py`: `DrawPicture` draws a picture from a page the model writes, for a Claude chat
  with no image model set up (`GenerateImage` sends it there;
  `docs/adr/2026-12-22-a-claude-atlas-draws-pictures-in-code.md`). The desktop app draws the page
  (`picture.render`), a side look with `drawn_picture_critic.txt` says what a stranger sees, three
  times at most, and `finish` publishes the picture with its page as a hidden copy
  (`published_files.drawn_from`), which `drawing` opens again by the picture's id in any chat. An
  unfinished drawing lives in the engine's memory only. `picture:<file id>` in the page places a
  picture the chat reaches. Its skill is `drawing-pictures`; measure a change to the skill, the
  critic or the look count with `evals/drawn-pictures`.
- `images.py`: `GenerateImage` makes a picture with the image model in use (`image_models.in_use`)
  and publishes it. With none, a profile whose chats run on the user's ChatGPT plan has that plan
  make it (`services.plan_pictures`, `harness/plan_pictures.py`;
  `docs/adr/2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md`): a Codex of its own starts with
  only its picture tool on, reads at most five reference pictures from its empty folder, and ends
  once the picture is there. A Claude chat is told to draw it (`draw_picture.py`), as any chat that
  can draw is where the model's account is out of credit (`image_providers.NoCredit`), with the line
  and link to pass on (`docs/adr/2026-12-23-openrouter-connects-by-signing-in.md`). ChatGPT Free, whose
  Codex makes none, a hosted Atlas on ChatGPT and every other profile get the Model setup card.

PublishFile publishes a task file as an immutable downloadable result, independently
retained from its session and cloud machine lifetime. It, `WriteDocument` and `WriteDoc` take
`summary` (`tools/document_summaries.py` `SUMMARY`): the one line Atlas writes on what the
file says, kept beside it (`store/document_summaries.py`, not a column, as the release before
inserts `published_files` by position) and shown under its title on its Documents card. Ownership is rechecked after transfer;
transient vision observations are not published by this tool. A cloud computer file `SendToUser`
attaches goes as it is at that send: a version this task
published that is still the file (the same digest, read with `published_results.cloud_file_digest`)
goes again, checks and all, and a file changed since is published anew; a file rewritten and sent
again in one turn went out as its first version. Each published file records the
cloud computer path it came from (`source_path`, in `published_files.normal_path`'s one spelling),
which a chat answer's `MEDIA:` line names; an
Office file on the cloud computer without retained document checks also attempts a PDF copy of
its pages (LibreOffice, in the task folder's `.atlas-previews/`; a file elsewhere in the home
folder is converted from the task folder too, as is a new task's `work/…` (in its task folder)
or `downloads/…` (the home folder's); an old task's, one the cloud computer's move-in answer said
had old folders moved, or any task's before it answered (`home_moves.may_have_moved`), is
wherever the move put it, so a copy
of the published bytes is uploaded to `.atlas-previews/<file id>/` and the converting command
removes it, converted or not), kept as a hidden published version (`copy_of`)
that `artifact.preview` serves when the file has no rendered preview of its own. XLSX publication
instead records independent checks of its unchanged formula caches on the engine, including
failed/unavailable checks, and uses the workbook grid without another cloud PDF attempt.
Then every PDF, Word, PowerPoint or Excel file it publishes, however it was made, goes through
the same checks `WriteDocument`'s do (`publish_checks.check_published`: the document worker in
`inspect` mode draws its pages, reads its text back and recalculates a workbook, then
`document_looks.inspect_images` looks at each page as the kind of page it is: a workbook's as its
print render, a deck's as a slide, and any other's as a printed document page, which blank space
below its text never fails). Every slide of a deck is looked at and each failing one named in
the warnings ("Slide 3: …"), so a deck's fix pass knows every slide to fix; any other file's
look stops at its first failed page. A slide is looked at alone and asked about the defects the
`slides-executor` skill checks for that one slide's picture shows (overflow, overlap and text over
the title, contrast, crowding, small text, an empty table row or band, leftover template text);
a storyboard's slides (`storyboard`) are never failed for their plan text. Whatever the look says,
a deck's slide text (its title, placeholders, text boxes and table cells, read back by the worker
as `Generated.slide_text`; speaker notes left out) that still holds words in square brackets
("[quantities]", "[Customer name]", "[TBD]"; a numbered citation such as "[1]" is none) fails its
content check, each slide named ("Slide 3: placeholder text left: [quantities]"): PR #276's last
slide kept "[quantities]" and its look passed it. WriteDocument, CheckDocument and PublishFile
all check it, a storyboard never; WriteDocument's inspection of a storyboard Atlas made (the
deck's builder reads its layouts that way) is checked as one, as CheckDocument's is. A storyboard is only
that plan (one line a placeholder, at most a one-cell table naming a visual; `DocumentSpec`
refuses more, so a finished deck can't skip its checks by the flag), keeps the flag in its kept
source so CheckDocument and a rebuild look at it as one, and never goes to the user's drive.
A look that stops partway keeps the slides it already failed. A CheckDocument `question` is
asked only of the slides or pages it names by number ("slide 3", "slides 2-4"; `_named`), else
of each by its number ("slide 2 of 3"), and its answer is never saved as the file's checks: a
question about slide 2 failed slides 1 and 3 and sent the correct deck out Unfinished, and told
to pass a slide it wasn't about, the look still failed one. A picture's placeholder takes no
text. It holds the slide's `picture`, named by its id as GenerateImage's reference pictures are
(`chat_pictures.py`: a file the user sent in this chat or with the card the task works on, else
one Atlas made; another chat's file is no picture), read in the tool and handed to the document
worker beside the spec, refused naming the slide when the id reaches nothing, the file as sent is
over the document input limit or isn't a PNG, JPEG, GIF, WebP or HEIC. python-pptx places no WebP
or HEIC, so one is redrawn as a JPEG, or a PNG when it has transparency (`pictures.for_a_slide`,
as the model's pictures are); the
writer puts it in the layout's first picture placeholder, cropped to fill it with its shape kept,
and refuses it on a layout with none, naming the deck's layouts that have one (a deck's result
says `picture: true` of each). A storyboard names a picture in a line, never holds one. Given no
picture, the placeholder stays on the slide, empty, as the slot the user puts their picture in
(drawn as blank space, offered by PowerPoint as "add picture"), and the slide look never fails a
slot kept for a picture, a line naming it ("Product photo") or a picture filling its frame.
A deck keeps each slide's picture as placed as its own hidden version (`copy_of`, named "<deck>
slide 3 picture.jpg"), and its kept source names that copy (`chat_pictures.kept_with`): a
picture the user sent reaches only its own chat, so a rebuild from another chat, or after that
chat was deleted, was refused it. A new id from another chat is still refused, and a picture
that can't be kept (the store full) stays named by its id. `WriteDocument` in `inspect` mode
reads a file and publishes nothing: published, the user's template became a file Atlas made,
which another chat found with SearchPublishedFiles and read with CheckDocument. A deck rebuilt
from its kept source starts on itself when it kept no start file (one saved before decks kept
theirs), never on python-pptx's blank deck. A file `SendToUser` attaches whose checks didn't
pass goes out marked Unfinished, and its result names what is left (`unfinished`); that send
never ends the turn, even with `end_turn`, and a turn that then ends with no text message after
it is told once what is left to tell the user (`undelivered_reply.UNFINISHED_UNSAID`): told only
by the result, the chat ended on the attachment 2 of 2 times. A deck's storyboard sent says in
its result that it is the plan, not the deck (`storyboard`), and never ends the turn either: a
one-shot, one-slide deck once went to the user as its storyboard. Sent, a storyboard is still
never delivered or finished work: Documents and What Atlas did leave it out, and only its file card
in the chat shows it, labelled a plan (`ArtifactView.storyboard`). Nothing was asked of such a file, so its content
check is `not_applicable`, never claimed. A check that failed or couldn't run (`unavailable`;
`Verification.outcome` `failed` or `not_run`) leaves the file unfinished: the result's message
says "Not finished", what went wrong and to fix it or tell the user, the file card says
"Unfinished", and Drive placement refuses it (`drive_files.failed`), even when the user asked
for their drive. A failed
PDF copy leaves other Office files published without one and logs why; the engine then draws
their pages when a preview first asks (`api/office_pages.py`). `pdf_copy_command` is the command,
which the cloud computer's conformance runs on a real deck (`tests/test_published_results.py`
keeps the two equal). The command names the file `./<name>`, never after `--`, which the cloud
computer's LibreOffice 7.4 refuses. `artifact.sheets` reads a published workbook (`.xlsx`, `.xls`) from the kept copy with
`file_text.extract` for the preview's grid (`api/file_reads.py`, which reads a sent workbook's
and a card's attached one's the same): each sheet's name and rows as the cells show
(calculated values; dates without a midnight time, `.xls` day numbers as dates, whole numbers
without `.0`, a percentage-formatted number as a percentage), blank cells past the last value
dropped, cut to 2,000 rows and 100 columns with `truncated`; a file it can't read is refused, and
the desktop shows its PDF instead. In chat, the prompt (`CHAT_FILE_CARDS`) tells Atlas to publish a
finished file and then write `MEDIA:<path>` where the user should see its card; when a run
completes, the harness publishes each named path the task hadn't, through this tool
(`docs/adr/2026-10-12-file-previews-open-in-a-side-pane-beside-the-chat.md`). The user's Save to
Drive is `artifact.save_to_drive`: the published bytes go up as a new file to the first connected
Google Drive (a resumable upload) or OneDrive (`Atlas/`, renamed rather than replaced), through
`connections.files.save`; no reconnect is needed, as both sign-ins already allow writing.

A spreadsheet, document or deck Atlas makes is also a Drive file, the user's own file in the Atlas
folder of their drive (`docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md`). The chat prompt (`DRIVE_FILES`) and the xlsx, docx and pptx
skills say so once, with no rules of their own: the answer names where it went and a follow-up
edits that same file, the tool result carrying the specifics. The step that publishes a file places it, in one place both ways
reach: `drive_files.place_published`, called by `WriteDocument` after the
file's checks are saved and by `PublishFile` (so a `MEDIA:` path the harness publishes too).
A file Atlas makes stays in Atlas, on its file card (Open preview, Download to the Mac's
Downloads folder), and the result's `drive_message` says so
(`docs/adr/2026-10-29-files-atlas-makes-stay-in-atlas.md`). Only when the call sets
`save_to_drive` (the user asked for it in their drive, in words or in the routine's own
instructions), or it is a new version of a file already placed, does an `.xlsx`, `.docx` or
`.pptx` (or a legacy `.xls`, `.doc`, `.ppt`) whose checks didn't fail go, without a card (a
requested edit in a private folder), to the first
connection, in the order connected, whose provider has a `drive_files` client and that lets Atlas
save files there, or the one the call's `drive_account` names (an account, or "OneDrive", "Google
Drive"; `drive_placing.chosen`), a new version to the drive its Drive file is in
(`connections.drive_placing.place`;
Google: a resumable upload converted to a Google Sheet, Doc or Slides file; Microsoft: the Excel,
Word or PowerPoint file itself in the OneDrive Atlas folder, its link the item's webUrl). A saved
Routine's run places it the same way, without a card, when its instructions say to. Atlas's own
work (`atlas_initiated`) asked to save it leaves it a chat file and brings
the `UploadFile` save card ("Save {name} to your drive", the result's `drive_card`,
bound to the task); approving it places the file as a Drive file, as `UploadFile` does
for any published spreadsheet, document or deck saved under its own name that isn't one yet. A
Subagent's or a round's work brings no such card. The Atlas folder is
found by the id `store.drive_files` recorded for the account, wherever the user moved it or whatever
they named it, and made anew at the top of the drive when there is none or it is trashed or
deleted, by one placement at a time across `atlas serve` and `atlas worker`
(`paths.atlas_folder_lock`), so files placed at once share one folder. Before placing a new file Atlas checks the folder is private to the user (`DriveFiles.private`:
Drive's `shared`, owner and shared-drive fields; OneDrive's permissions, any but the owner's
counting): a shared one sends the file to the top of the drive instead, private, the result's
`drive_problem` `folder_shared` and `drive_message` saying why. Placing never shares anything. A new version the same task publishes under the same name goes into the same OneDrive file
(its content replaced, its name kept), unless the user removed it from their drive
(`drive_follow_ups.still_there`), when it becomes a new one. Others seeing it now
(`connections.files.only_the_rep_sees`) also makes it a new one, and so does Google Drive always:
Drive v3 takes no If-Match on an upload, so checking first and saving after could write over an
edit the user made in between (`DriveFiles.replacing` is None there); the result's
`drive_message` says why (`Placed.left`, `shared` or `unguarded`). A OneDrive file is replaced
only in the one upload that carries what Atlas last wrote as If-Match (`drive_files.version`,
`FileItem.version`: OneDrive's cTag), so after the user's own edit nothing is written over and the
new version stays a chat file, `drive_problem` `refused`, its `drive_message` naming how to make
the change in that file (`NotPlaced.changed`). After a Google conversion Atlas reads the new
file back and compares it with what it made (`integrations.office_outline`: sheet names, formula
cells and charts; slides; pages when the checks counted them), never trying again. The record (`drive_files`: provider, account, file and
folder ids, kind, link) is the published file's `drive_file` on the wire, and the tool result
gives `drive_file` (provider, account, app, link and the drive's `file_id`) and `drive_message`
naming the account for the answer (and, for a Google file, that a later change is made in it with
`RunGoogleMethod`), and `drive_lost` (a sentence for each thing the conversion lost) when it lost anything.
A file that can't be placed stays a chat file with Save to Drive, its Drive problem kept beside it
(`drive_files.note_problem`, the published file's `drive_problem` on the wire) and given as
`drive_problem` with `drive_message`: `needs_reconnect` (the connection's sign-in is gone; in a
chat a Connect card, `connect_card`, asked once a session and published after the step, which
holds nothing up), `not_connected` (no drive, none that allows files, or not the one named),
`too_big` (past what the drive takes as a Drive file: Drive converts a document up to 50 MB and a
spreadsheet or deck up to 100 MB, Graph takes 250 MB at once; or the drive answering 413) or
`refused` (the drive refused it, in its own words, or didn't answer). PDFs, CSVs, Markdown, text
and web pages are never placed. A cleaned or rebuilt version of a file the user sent (a message
file as a document tool's `source`) is a new published file, so a new Drive file; the message
file never changes. Remove file (`artifact.delete`), deleting a chat (`session.delete`) and Forget
everything (`rep.forget`) remove only the published file and its Drive file record (the store's
cascade); none calls the drive, and deleting the account is the server's, which never starts the
engine (`tests/api/test_drive_files_removing.py`). Preview
and Download read the Drive file as it is now, else the version Atlas made, `stale` or `removed`
(`connections.drive_reading`; `docs/guides/api/published-files.md`). An email (`SendEmail`, `SaveEmailDraft`)
attaching a published file with a Drive file attaches that same read, made once when the card is
(`connections.drive_attachments`; `tests/api/test_drive_files_email.py`): the Office file as it is
now (a Google file's .xlsx, .docx or .pptx export, named and typed so) kept as a hidden published
version (`copy_of`) whose entry the card pins, so the card opens and Send attaches exactly those
bytes whatever the user changes after; a Drive that can't be read attaches the version Atlas made,
its entry's `drive_state` `stale` or `removed`, which the card's line and the tool's message say.
Attaching only reads the Drive file and never shares it; a link instead is the user's to ask for,
through the sharing card.

A follow-up change to a Google Drive file, in the same chat or a later one, edits that same Sheet,
Doc or Slides file through `RunGoogleMethod` (`drive_follow_ups`;
`tests/api/test_drive_files_follow_ups.py`): the publish step's and `UploadFile`'s
results name its `file_id`, and a later chat finds it with `SearchConnectedFiles`, by its id
wherever the user moved it. A requested edit runs without a card, as any requested file edit does;
Docs and Slides edits carry `writeControl.requiredRevisionId`, so after the user's own edit Google
refuses one and the result asks Atlas to read the file again and redo it. `WriteDocument` from a
published file whose Google Drive file is still there, made by other work, is refused, naming
`RunGoogleMethod` and the file id (`before_edit`; one this work made is a new version, as above);
one that can't be reached to tell is refused saying why. A Drive file the user trashed or deleted is
never restored or looked for: `RunGoogleMethod` / `RunMicrosoftMethod` refuse an edit of it
(`gone_before_call`, by `drive_files.newest_of`), naming `WriteDocument` from the published file
with the last version Atlas has, whose new file becomes a new Drive file, its result's
`drive_gone` telling the answer the original is gone; and `SearchConnectedFiles` lists the
Drive files Atlas made that match the name asked for but Drive no longer finds, at most three
looked for in the drive, at once, and only in an account whose search answered in full (not one
that failed or filled its page; `removed_matching`, `drive_files.made_in`), under `removed` with
that `published_id`.

A follow-up change to an Excel Drive file in OneDrive edits that same workbook through
`RunMicrosoftMethod`'s workbook methods (`tests/api/test_drive_files_follow_ups_excel.py`): the
publish step's `drive_message` names its `drive-id` and `driveItem-id`; an edit runs without a
card while only the user sees it, guarded by its eTag, so after the user's own edit Atlas reads it
again and redoes it; one the user shared, or a workbook Atlas didn't make, gets the
`microsoft.request` card. `WriteDocument` from its published file, made by other work, is refused
as a Google file's is, naming `RunMicrosoftMethod` and the ids; a deleted one goes into a new Drive
file as above.

A follow-up change to a Word or PowerPoint Drive file in OneDrive, which Graph can't edit
piecemeal, is `WriteDocument` from its published file under the same name, in any chat
(`drive_replacing`; `tests/api/test_drive_files_follow_ups_word_*.py`): Atlas reads the item's eTag,
then the file as it is now (`drive_reading.office_now`, the file found there by `before_edit`
not looked for again), makes the edit from it with the usual checks and publishes the new file,
and, once they passed, replaces that same item's content with If-Match on that eTag
(`replace_published`), the new file then sharing the Drive file: its id, link and sharing stay,
and OneDrive keeps the old version. After the user's own edit OneDrive refuses it (412) and nothing
is replaced, the new file removed again so nothing is published, the result asking Atlas to run
`WriteDocument` again from the file as it is now; a new file Atlas can't keep (storage full)
replaces nothing; one whose checks failed stays a chat file, its `drive_message` saying the Drive
file was not changed. This replacement is an edit only for a Drive file Atlas made that only the user sees, at the
user's request (`drive_files.asked`): a shared one, or one in Atlas's own work, is refused,
nothing changed; a file Atlas didn't make is replaced only through the
`microsoft.request` card (`docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md`). Under a
new name the edit is a separate new file.

Publication returns a retained {published_id, expected_digest} handle and explicit profile-owned
lifetime. SearchPublishedFiles supplies digest/source task/source path; CopyToCloudComputer returns the
actual copied digest. Temporary command /tmp and task-owned work/downloads paths are not retained
handles; later tasks use the explicit saved version without borrowing another task's root.
Screenshot guidance prefers a readable viewport and distinguishes captures from native exports.
