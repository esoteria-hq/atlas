# Google Drive is read-only, plus the files Atlas makes

Status: accepted; its `drive.readonly` part superseded by
`docs/adr/2026-12-04-google-drive-is-the-files-atlas-makes-and-atlas-leaves-google-chat.md`,
which asks for `drive.file` alone.

Atlas asks Google for these Drive and document scopes: `drive.readonly` to search
and read every file, `drive.file` to make files and change the ones it made, and `documents`,
`spreadsheets` and `presentations` to edit what any Doc, Sheet or Slides deck holds. It no
longer asks for full `drive`, which also let it rename, move, share and delete any file in the
user's Drive.

Google's verification asks why an app needs each restricted scope, and full Drive is the hardest
to defend. Gmail keeps Atlas's yearly security assessment (CASA) in any case, since every scope
that reads mail is restricted; this change makes the Drive part of the review the easy one.

## Considered options

- **Keep full `drive`.** Nothing Atlas does today breaks, but the review has to justify access to
  delete and share every file, which Atlas never does on its own.
- **Only `drive.file`.** Drive leaves the restricted list altogether, but Atlas can no longer
  search or read the user's own files or hear when they change, which a sales agent needs.

## Consequences

- Renaming, moving, sharing or commenting on a file Atlas didn't make is refused by Google. The
  Google catalogue's Drive note tells the model so, and to edit content through Docs, Sheets or
  Slides instead.
- A comment or reply on a file Atlas didn't make is refused at the call, before any card, not
  only by Google after the user approves it (`Method.made_only`); the model is told to answer the
  person by email or Slack instead.
- Accounts connected before this keep their full `drive` grant until they reconnect, and still
  count as having Drive.
- The Google Cloud project's Data Access page has to list the new scopes and drop `drive` before
  verification is submitted.
