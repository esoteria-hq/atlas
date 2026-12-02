# File previews open in a side pane beside the chat

A file Atlas makes in chat is a card where its answer names it on a `MEDIA:` line (Hermes's
delivery), and Open preview shows the file in a side pane to the right of the messages, as Claude
shows an artifact; the Screen now shares that pane. Before, a session was one column
(`.scratch/main-window/spec.md`: "No work pane"), its files appeared only after a reload as a grid
at the end of the reply, and Open left the chat for the Trail. The pane shows one item at a time
with a switcher of what the rep opened in the session, takes the page when expanded, and covers
the chat on a narrow window. A finished answer's newest file opens there only while it is empty
and the rep hasn't closed it in that session, so Atlas never replaces what the rep is reading.

The card trusts the published copy, never the cloud computer: the engine records the path each
file was published from and publishes any path an answer names that its task hadn't, so a card
opens while the cloud computer sleeps. An Office file Atlas made some other way than checked
document creation has no rendered preview, so publishing it also keeps a PDF copy LibreOffice
makes on the cloud computer, which `artifact.preview` serves in its place. The window's policy now lets pictures and videos show
from local `blob:` copies, as the Trail's previews already made them.

## Considered options

- **Tabs across the pane** (Hermes). Rejected: more chrome in a narrow column; the switcher holds
  the same list.
- **A file event on the wire instead of `MEDIA:` lines.** Rejected by the product owner in favour of
  Hermes's way; the engine-side publishing at run end keeps it from depending on the model saving
  first.

## Amended 2026-11-04: a picture opens large, never in the pane

A picture is not previewed in the pane. Wherever it is pressed (a chat, a card, Documents, What
Atlas did, the user's Mac) it opens in the picture viewer: large in the middle of the window over
the dimmed app, its caption under it, with Download and Close, as Grok Bot shows one. A finished
answer offers the pane only its newest file that isn't a picture. The developer decided this on
2026-11-04 from Grok Bot's viewer (`.scratch/verification-2026-11-03/issues/78-pictures-open-large-not-in-the-side-pane.md`):
a picture Atlas just made had popped open in the pane. Documents (PDF, Office files, sheets,
words) keep the pane, where they are read beside the chat.
