# Google task procedures

## Docs

Read the document and its structure before editing. Use SearchGoogleMethods for the specific content/formatting operation; use the returned request schema and stable ranges. Re-read affected content after edits.

## Drive

In Google Drive, Atlas may see only the files it made, and then a search finds only those (its results say so). For a Doc, Sheet or Slides file that a search doesn't find, if the user, an email, or a message already gave its file or spreadsheet ID or link, pass that ID or link directly to ReadConnectedFile or RunGoogleMethod (Sheets, Docs, or Slides methods) instead of stopping; only ask the user for its link when you have neither an ID nor a link. For any other file of theirs, ask them to send it in the chat. Preserve file IDs, inspect mime type and parent folders, then read or modify the exact target. Separate content edits, moves and sharing; account grants may differ.

## Sheets

Inspect spreadsheet/sheet IDs, ranges and existing cell/formula types. Use explicit ranges and preserve formulas unless the request changes them. Check returned values or read back results; do not claim recalculation from merely writing a formula.

## Slides

Inspect presentation, page and object IDs before changing shapes/text. Use the discovered batch-update schema where offered and inspect resulting slide content; do not assume a source bridge tool name exists.

## Mail and calendar

Use native email/calendar tools for their workflows. Preserve thread/event identity, timezone and attendee details. Drafting is separate from sending or inviting, and event visibility is not booking authority.
