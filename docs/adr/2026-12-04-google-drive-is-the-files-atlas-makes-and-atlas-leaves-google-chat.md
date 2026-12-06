# Google Drive is the files Atlas makes, and Atlas leaves Google Chat

Status: accepted. Supersedes the `drive.readonly` part of
`docs/adr/2026-11-05-google-drive-is-read-only-plus-atlas-files.md`.

To get past Google's 100-user cap, Atlas's sign-in has to pass Google's verification, where every
restricted scope is defended on its own and each one slows approval. So Atlas no longer asks for
`drive.readonly`, `chat.messages` or `chat.spaces.readonly`. Drive is now `drive.file`: the files
Atlas made, or ones the user gives it. Docs, Sheets and Slides keep their own scopes
(`documents`, `spreadsheets`, `presentations`), which are sensitive but not restricted. With them
Atlas reads and edits any Google Doc, Sheet or Slides file the user names by its link or id,
through those apps' own APIs. Gmail's `gmail.modify` is the only restricted scope left.

## Considered options

- **Keep `drive.readonly`.** Atlas keeps searching and reading every file in the user's Drive
  and hearing when any of them changes, but verification has to defend reading all of it, on top
  of Gmail's review.
- **Keep Google Chat.** Only the Google catalogue (RunGoogleMethod) used it, and Chat's
  observation was already retired, so it carried a restricted scope for little use.

## Consequences

- The user loses three things. A Drive search across their own files now finds only the files
  Atlas made. Atlas can't read their PDFs or Office files in Drive. Atlas no longer notices
  changes to their own documents. Search results and the tools' descriptions tell the model so.
  A file Drive won't show Atlas is refused with what Atlas can read instead.
- Atlas reads a Doc, Sheet or Slides file through Drive first, then through its own app's API
  when Drive won't show it. One read path serves both grants.
- Drive's change feed and comments carry on for the files Atlas made. Google leaves the user's
  other files out, so nothing fails and nothing shows as broken. A routine can't watch another of
  the user's files, so saving one that names such a file is refused, pointing to a schedule that
  reads it by its link.
- Atlas can't see who a file it didn't make is shared with. A check that lets an edit go without
  a card only when the user alone sees the file counts such a file as seen by others, so it keeps
  its card. A Doc, Sheet or Slides edit the user asks for in a chat doesn't use that check. It
  goes through the action review as before, so an edit to the user's own file there runs as any
  requested edit does.
- Accounts connected earlier keep `drive.readonly`, or full `drive`, until they reconnect. Those
  grants still count as Drive and still read all of it, and a reconnect asks only for the new
  list. Chat leaves every account's products at once.
- The Google Cloud project's Data Access page must drop `drive.readonly`, `chat.messages` and
  `chat.spaces.readonly`, and the Chat API can be disabled, before verification is submitted.
- Full Drive reading can come back later as its own product, with its own scope and its own
  defence in verification. Grant-aware search results and the Drive-first read path already
  handle an account that holds it.
