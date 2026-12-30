# Library

Library is the unified gallery for everything Atlas wrote, built, or saved across Briefs, Documents, Decks, Sheets, Pictures, Canvases, Apps, Video and audio, and Files and links, each piece's cover drawn from what is inside it, with search, category tabs, Grid/List switching, pinning, and bulk download.

## Sub-features

- `library-header` Heading `Library`, and `button "New"` (a menu of what can be made).
- `library-controls` Inside `region "Library"`: `textbox "Find in library"`, `button "Download all · <N>"`, `radiogroup "View"` (`radio "Grid"`, covers along a lane; `radio "List"`), and `tablist "Library categories"` (`All`, then only the kinds that hold something: `Briefs`, `Documents`, `Decks`, `Sheets`, `Pictures`, `Canvases`, `Apps`, `Video & audio`, `Files & links`, each with its count). Once something is selected, `button "Download selected · <N>"` takes its place, with `button "Clear selection"`, and `button "Select visible"` (reads `Select all`) while more could be.
- `library-items` Date-grouped items (`region "Today"`, etc.) with per-item open button, `button "Select <title>"` (for downloadable files), and `button "Pin <title>"`.

## How to get to it (user POV)

- Left rail `navigation "Atlas"` › `group "Your business"` › `button "Library"`.
- ⌘K (`Search or ask`) › `Library`, or `$V say "open library"`.

## Driving it with atlas-verify

Preconditions: baseline run, or seeded productivity run with `seed-documents.py` and `seed-make.py` so items populate multiple categories.

- **Open Library.** `$V click button Library --exact --in navigation:Atlas`: `$V title` reads `Library · Atlas`; `region "Library"` shows `textbox "Find in library"`, `radiogroup "View"` (`Grid` checked), and `tablist "Library categories"`.
- **Filter and switch view.** `$V click tab Briefs`, `$V click radio List --exact`, `$V fill textbox "Find in library" "Globex"`: list narrows to matching briefs; clear search and switch back to `All` and `Grid`.
- **Pin an item.** `$V click button "Pin <title>"`: item moves into the pinned shelf; `$V reload` keeps it pinned.
- **Proof.** `$V screenshot library/<step>`, `$V snapshot library/<step>`.

## Gotchas

- `Library` is a rail row since 2026-12-25 and no longer in the account menu. Make has a `Library` button too: use `--in navigation:Atlas`. The row stays lit on Documents, whose crumb goes back to Library.
- Clicking a `Brief` opens it in Documents (or the Primary teammate chat if delivered there); clicking a `Make` piece or `App` opens Make.
- Not driven yet: bulk selection and `Download all`, pinning persistence across reload, and `Canvases`/`Apps` populated tabs.
