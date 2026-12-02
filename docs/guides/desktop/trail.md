# The Trail

The Trail (What Atlas did). Moved from `desktop/AGENTS.md`.

- The Trail (`app/trail/`): everything Atlas made, did and learned, newest first by day, under
  its tabs, with Find and Show earlier (`useTrail` reads a page at a time from the engine's
  `trail.list` in every build, `api/engine-trail.ts`; Find's words go to the engine once the user
  pauses, so they reach the whole Trail). A row the user hasn't seen is raised for the visit, and
  leaving the page tells the engine (`trail.read`). There is no side pane (issue 76, one door): What Atlas did in the rail's account menu (with its page's `layers` icon, first after the account line, `ACCOUNT_MENU` in `shell/nav.ts`, off the rail's rows so the chats have its room) and ⌥⌘I (`Shell.tsx` `useTrailKey`; View › What Atlas did, `main/app-menu.ts`, the developer tools on ⌥⌘J) open the page. Its heading carries what Atlas is watching (`trail/Watching.tsx`, `source.list` with the connectors' names: "Watching Google: Gmail and Calendar · 4 routines on"; paused, unreachable or nothing connected said as such, never that nothing is watched while an app is). Grow and Save doors show only with money in them (`hasMoney`); Answers always. A day's Behind the scenes, closed, sums its housekeeping in plain words with counts (`behindSaid` by `origin`: "Kept 142 Rolodex pages up to date · Ran your mail digest routine · Checked 1 open item · Learned 3 things about how you work"), its rows listed once opened. Written for you lists finished files only (the engine's `trail.files`). A record opens where
  its link leads (`app/shell/links.ts`, shared with a document's sources); a link to a page not
  ported yet leads nowhere, so its row is disabled until that page joins `placeOf`. The Trail
  keeps its place (tab, Find, focus) while files open and close in it (`KEEPS_ITS_PLACE` in
  `nav.ts`: the shell doesn't remount it within its own visits). A file opens beside the list
  (`app/files/FileView.tsx`, the Trail on id `f:<file id>`):
  pdf.js draws a PDF's pages (loaded only when one opens), an Office file shows the PDF Atlas
  makes of it, a text file its words (data, code, logs, and the words the engine's reader makes of
  a notebook or an email file; code coloured in the languages `code-colours.ts` loads); a Drive
  file's grid and pages are the file as it is now (`filePdf`, `fileSheets` answer the engine's
  `drive_state` too), with one line when they are the version Atlas made: "It may be out of date"
  (`stale`), or that it was removed from the user's Drive or OneDrive (`removed`, after which the
  session's files are read again, so its card gives up Open in {app} for "Removed from your
  Drive"); Download is the file as it is now (`fileDownload`: a chunked read sized by its first
  chunk, saved under the name the engine gives, `territory.xls` in Google coming as
  `territory.xlsx`) and saves through main (`main/downloads.ts`), its one toast saying when it is
  the version Atlas made (`app/files/download.ts`). Its keys (`FileKeys.tsx`, the Trail's and a
  Documents document's) are, for a Drive file (`drive_file`), Download and Open in {app} or the
  removed line (`DriveFileKey.tsx`, shared with the chat's cards and the side pane), never Save
  to Drive; for any other file Download and Save to Drive through the engine
  (`artifact.save_to_drive`: into the user's first connected Google Drive or OneDrive, a
  spreadsheet, document or deck as a Drive file, its link back, or why not: no Drive, file gone,
  couldn't place it).
