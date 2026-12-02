# Presentations

- Atlas builds a deck with `WriteDocument` (the `pptx` skill), or with python-pptx in the terminal for richer layouts. The HTML-slide pipeline below needs scripts this package lacks: take its design rules, not its build steps.

- A deck is authored as one standalone HTML file per slide plus a shared `deck.css` and a `deck.json` manifest. It is assembled and gated deterministically, then exported, as PPTX by default.

- The per-slide sources under `.src/slides/` are the editable truth for every revision. Slide IDs never renumber.

## Follow these rules on every slide

- Use sentence case everywhere, stat labels included. Never use `text-transform: uppercase` or `letter-spacing` on any text.

- Leave out slide furniture. Pills, subtitles, summary lines, eyebrows, kickers, badges, chips, tags and captions do not belong anywhere on a slide.

- Make the cover the deck title over its hero image and nothing else.

## Read what the task needs

- For a new deck, read the [build workflow](presentation/references/workflow.md) and the references it names. For a change to an existing deck, read the [editing guide](presentation/references/editing.md) and the references it names.

- Read [visual planning](presentation/references/visual.md) to resolve the StylePlan, and the [theme guide](presentation/references/theme.md) to generate or apply a saved theme.

- Read the shared [chart guide](charts.md) (missing) for slides that plot data, and the shared [map guide](maps.md) (missing) for slides that show a place or a map.

## Use the bundled scripts

- `hatch-slide-style` (missing) compiles the StylePlan.

- `scripts/embed_deck_fonts.mjs` (missing) subsets the theme's webfonts and embeds them into `deck.css`. A font that will not download produces a warning, never a blocked deck.

- `scripts/assemble_deck.mjs` (missing) validates the slide files against the manifest, enforces CSS scoping and writes the combined document. A non-zero exit means the deck cannot ship.

- `scripts/render_audit.mjs` (missing) renders the slides and runs the deck gates. The workflow names its flags.

## Verify before delivery

- Run the gates, then read every slide image fresh before returning a link. The [artifact verification guide](verification.md) (missing) lists what to look for.
