# Atlas reads a document's comments with its changes

Status: accepted (ESO-243).

A comment on a Google Doc shared with the user ("Can you approve the pricing section by Thursday
so legal can sign off?") is often the one thing in it addressed to them, and Atlas never read
one: it observed a changed Drive file as its metadata and exported text
(`api/google_current.py`), and nothing in `atlas/` called Drive's comments API.

Now, whenever Atlas observes a change to a native Doc, Sheet or Slides file (the `google.drive`
observer), it also calls `comments.list` (`api/drive_comments.py`):

- from the time of the newest comment the last kept observation of the file read
  (`startModifiedTime`, Drive's clock, so the two clocks never meet), or every comment the first
  time, when only open ones are shown;
- with an explicit `fields`, which Drive requires of every comments method;
- keeping the new comments and replies (who wrote them, their words, the document's words they are
  on, whom they @-mention or assign, a reply that resolved or reopened its comment) as
  `new_comments` beside `since_last_read`, at most ten of 500 characters, which the Decision model
  reads as lines: `Dana Reyes commented on "$18,000 for the 90-day pilot": "Can you approve the
  pricing section by Thursday so legal can sign off?" (mentions you)`.

The time of the file's newest comment (`comments_read_to`) and Drive's `version` join the file's
fingerprint, so a change that brings only a comment, text and modifiedTime as they were, is not
dropped as the version Atlas has seen. A fresh read of a document carries its open comments, so
the Wake-up sees the comment Jev woke it for.

Reading comments needs only `drive.readonly` and writes nothing
(`2026-11-05-google-drive-is-read-only-plus-atlas-files.md`). A list Drive refuses (a 4xx, such
as a file whose comments the user may not see) is logged and the change observed without it, its
comments read as the last read left them. A list Drive fails on (a 5xx, still busy after Atlas's
wait, or no answer) leaves the change unobserved and the page of changes is read again a minute
later (ESO-286): kept without it, a change that brought only a comment would match the
fingerprint Atlas already has and be dropped.

Drive doesn't say in which order `comments.list` gives comments, so a new one can be on any page:
Atlas reads every page, at most ten of 100 (ESO-286).

## What Google documents, and what it doesn't

- Documented: `comments.list` works with `drive.readonly`, requires `fields`, filters by
  `startModifiedTime`, and a comment's `modifiedTime` covers its replies; it costs what
  `changes.list` does. Drive's `version` "reflects every change made to the file on the server,
  even those not visible to the user".
- Not documented: whether a comment puts the file on Drive's change feed (`changes.list` and its
  push channel) or moves its `modifiedTime` or `version`. A push's `X-Goog-Changed` names only
  content, properties, parents, children and permissions. So Atlas may never be told of a comment
  that changes nothing else; it then reads it with the file's next change.
- The backstop: Google emails people a comment @-mentions or assigns (and those who chose "All
  comments" for a file), and that mail reaches Atlas through Gmail as any email does.

## Considered options

- **Workspace Events subscriptions to comments.** Developer Preview only; Atlas can't ship on it.
- **The Drive Activity API.** Tells of comments, but needs a new scope and another Google
  verification argument.
- **Reading comments only on a Gmail notification.** Misses comments that mention nobody, and the
  file's comments would wait for the mail.

## The probe to run on a real account

On a test account with a Drive channel open: note `changes.getStartPageToken` and the file's
`modifiedTime` and `version`; add a comment (no edit) from another account; then read
`changes.list` from that token, the file's `modifiedTime` and `version` again, and whether a push
arrived and with which `X-Goog-Changed`. Repeat for a reply and a resolve. If the feed lists the
file, a comment wakes Atlas within a notice; if not, it reaches Atlas only with the file's next
change or Gmail's notification, and a timed look at recently commented documents is the next
decision. Whether `version` moves says whether keeping it in the fingerprint does any work.
