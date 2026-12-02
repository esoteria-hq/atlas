# Docs are edited by the user and Atlas, in versions

A Doc is a Markdown document beside the chat that the user and Atlas both edit, as Grok Bot's
WriteDocument makes one: Atlas writes it with `doc_write`, its card in the chat opens it in the
side pane, where the user reads it as a page and edits its Markdown, and Atlas reads the user's
edits back with `doc_read`. Every save, by either, is a version (`store.docs`), and a save names
the version it was made from: when another version landed meanwhile the save is refused and
nothing is written. The user keeps their words in the box and opens the newest version; Atlas is
told to read it again. Neither ever writes over an edit it hasn't seen.

## Considered options

- **Last write wins:** simplest, but a routine's or a follow-up's update would silently drop an
  edit the user just made, the failure the user would trust least.
- **Merging both edits:** no conflict to show, but a merged Markdown can say what neither meant;
  a refused save is plain and rare.
- **A live shared editor (Grok Bot's is TipTap with presence):** out of scope; the side pane edits
  one version at a time.

## Consequences

- A Doc's card is the published file of the version Atlas wrote (`<title>.doc.md`); any of its
  files opens the newest version, and Download saves that version's Markdown, the user's edits in
  it. Each save rewrites the Doc's files to its newest version, the one kind of published file
  whose bytes change, so sharing, attaching or saving a card to Drive sends the edits too. Every
  card of a Doc, an earlier one as well, shows and sends its newest text: a Doc is one document,
  and its history is its versions, not its cards. Only `doc_write` makes a Doc; another file of
  that name is Markdown.
- "Document" stays the word for what Atlas wrote for the user to read; "Doc" is the one both edit.
