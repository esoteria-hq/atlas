# A key that acts takes only a fresh press

Status: accepted (2026-11-12).

A held key's repeats never act. One guard per page, `desktop/src/renderer/components/fresh-press-guard.ts`,
listens on the window in the capture phase and refuses, before anything else hears it:

- a held Return's repeats on a control that acts (a button, a link, a menu item, an option, a
  switch, a checkbox), in a one-line field, and in a field marked `data-acts-on-return` (one that
  sends on Return, like the chat composer);
- a held ⌘ or Ctrl+Return anywhere (it never types; where it does anything, it sends);
- a held Return's repeats that land somewhere other than where it went down (on what its press
  opened);
- a held Space's repeats on a control that acts, and a Space let go on a key it did not go down on.

The main window, the pill and a Canvas install it. Every other held key works as the system
makes it. A held Return or Shift+Return types new lines in a text area or a document, a held
Space types, pages or moves a slider, and arrows walk a list. A Screen taken over forwards every
key to the cloud computer on every platform (`data-keys-pass`).

Before, a held Return pressed whatever had focus once per repeat. That meant a card's main key, a
plain button or link, a form, and a field that sends on Return. A row opened by Return then sent
the rest of the hold into whatever it opened. Main repeated a held Return in 7 of the spike's 8
cases, and in the real app 21 keydowns gave 21 presses.

## Considered options

- **A wrapper at every key, link, form and field.** The FE branch had 153 call sites, each one
  easy to miss in new code. Rejected: one guard per page covers raw elements wherever they are
  drawn. `tests/renderer/fresh-press-guard-inventory.test.ts` fails on a new page, frame or early
  key listener that would escape it, and on an unmarked multi-line field that acts on Return.
- **Refuse every held Return and Space.** This is simpler, but it swallowed new lines in documents
  and text areas, paging by Space, and every key on Windows' Screen take-over. Rejected.
- **Mark the fields that type rather than the ones that act.** Rejected: a field that types is the
  common case, and an unmarked new one should fail safe only where Return acts. The inventory
  test names every multi-line field that reads Return.
