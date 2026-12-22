# What opens floats in front of the page

Every form, app's settings, routine and confirm slid in from the right edge as a full-height
drawer, while other questions opened as centred dialogs in seven widths and six heights. The user
was sent to the edge of a wide screen to finish something started in its middle, and the same kind
of question looked different each time.

## Decision

- **Something to answer, edit or confirm opens as one floating window** in front of the page
  (`components/modal.tsx`; a dialog with its own insides takes `size` on `DialogContent`). It has
  three widths: `sm` (440 px, a question or a few fields), `md` (560 px, most of them) and `lg`
  (720 px, something read). Its top stays where it opened and it grows down, so nothing jumps; its
  keys are pinned to its foot, the main one at the right end.
- **The right side of the screen holds only what the user works beside**: a chat's side pane with
  its files, a document, the browser or code. Covering the chat with those would stop the work.
  A teammate's details are not that, so pressing their name opens a window; their files and browser
  open from the panel key at the top right, as in every chat.
- Nothing slides in from an edge. A small choice belonging to one key stays a menu under it.
- **Nothing typed is lost to a stray press.** With words in a field, a press outside does nothing and
  Escape leaves the field before it closes the window. A search has nothing to lose, so it closes.
- The Calendar's Find a time and New meeting were panels that pushed the page down; they are windows
  too.
