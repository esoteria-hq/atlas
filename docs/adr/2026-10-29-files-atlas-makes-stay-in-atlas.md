# Files Atlas makes stay in Atlas

Status: accepted. Supersedes `2026-10-21-office-files-live-in-the-reps-drive.md`.

A spreadsheet, document, deck or any other file Atlas makes stays in Atlas, on the user's profile,
shown in the chat as a file card with Open preview and Download. Download saves it to the user's
Mac, in their Downloads folder. Atlas puts a file in the user's Google Drive or OneDrive only when
the user asks for it in words ("put it in my Drive") or in a routine they set up to save there, and
makes a native Google Doc, Sheet or Slides file only when asked for one. The developer decided this
on 2026-10-28: the user never chose to have Atlas's files land in their Drive, and Grok Bot and Muse
both keep what they make in their own store until the user downloads or uploads it.

## Consequences

- An edit to a file Atlas made changes Atlas's copy, rebuilt from the source Atlas keeps beside it.
  An edit to a file the user saved to their Drive happens in that Drive file.
- A file the user already has in their Drive is still edited in place, with the provider's own
  revision check, so the save fails if the user changed the file in between. Where a provider has no
  such check, Atlas saves a new file beside the original instead of replacing it.
- Every file Atlas makes is checked before the user gets it, however it was made. If a check still
  fails after Atlas tries to fix the file, or can't run, Atlas doesn't present the file as finished:
  it says what failed and offers the unfinished version.
