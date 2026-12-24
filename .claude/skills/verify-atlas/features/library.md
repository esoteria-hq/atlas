# Library

Library is the unified gallery for everything Atlas wrote, built, or saved across Briefs, Canvases, Docs and decks, Apps, Media, and Files and links, with search, category tabs, Grid/List switching, pinning, and bulk download.

## Sub-features

- `library-header` Heading `Library`, `list "At a glance"` (`<N> items`, `<N> briefs`), and `button "Create"`.
- `library-controls` Inside `region "Library"`: `textbox "Find in library"`, `button "Select visible"`, `button "Download all · <N>"`, `radiogroup "Library view"` (`radio "Grid"`, `radio "List"`), and `tablist "Library categories"` (`All`, `Briefs`, `Canvases`, `Docs & decks`, `Apps`, `Media`, `Files & links`, each with its count).
- `library-items` Date-grouped items (`region "Today"`, etc.) with per-item open button, `button "Select <title>"` (for downloadable files), and `button "Pin <title>"`.

## How to get to it (user POV)

- Left rail account menu (`button "account and settings"` › `menuitem "Library"`).
- ⌘K (`Search or ask`) › `Library`, or `$V say "open library"`.

## Driving it with atlas-verify

Preconditions: baseline run, or seeded productivity run with `seed-documents.py` and `seed-make.py` so items populate multiple categories.

- **Open Library.** `$V click button "account and settings" --in navigation:Atlas`, `$V click menuitem Library --exact`: `$V title` reads `Library · Atlas`; `region "Library"` shows `textbox "Find in library"`, `radiogroup "Library view"` (`Grid` checked), and `tablist "Library categories"`.
- **Filter and switch view.** `$V click tab Briefs`, `$V click radio List --exact`, `$V fill textbox "Find in library" "Globex"`: list narrows to matching briefs; clear search and switch back to `All` and `Grid`.
- **Pin an item.** `$V click button "Pin <title>"`: item moves into the pinned shelf; `$V reload` keeps it pinned.
- **Proof.** `$V screenshot library/<step>`, `$V snapshot library/<step>`.

## Gotchas

- `Library` has no top-level rail button; it lives in the account menu under `WORKSPACE_ITEMS` (`Library`, `Memory`, `Activity`).
- Clicking a `Brief` opens it in Documents (or the Primary teammate chat if delivered there); clicking a `Make` piece or `App` opens Make.
- Not driven yet: bulk selection and `Download all`, pinning persistence across reload, and `Canvases`/`Apps` populated tabs.
