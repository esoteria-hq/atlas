# PDFs

- A PDF is authored as HTML with print CSS and rendered through the shared capture engine. The kept source under `.src/` is the editable truth for every revision. Regenerate the PDF from it after each change, never patch the PDF itself.

- Atlas makes a PDF with `WriteDocument` (the `pdf` skill); for print-CSS layouts, print the HTML with headless Chromium in the terminal. The render and validation scripts named below are missing.

## Read what the task needs

- Read the [PDF workflow](pdf/references/workflow.md) for every build or edit. It covers authoring, rendering, the render gates and the validation loop.

- Read the [visual guide](pdf/references/visual.md) for design and layout, and the shared [prose guide](prose.md) (missing) for what the words say.

- Read the shared [chart guide](charts.md) (missing) when the document plots data, and the shared [map guide](maps.md) (missing) when it shows a place or a map.

- Read [working with existing PDFs](pdf/references/existing-pdfs.md) to read, merge, split or extract from a PDF the user supplied, or to fill a PDF form.

## Use the bundled scripts

- `scripts/render_audit.mjs` (missing) renders the HTML source to a PDF and page images and runs the render gates. The workflow names its flags.

- `scripts/validate_pdf.sh` (missing) checks integrity, page metadata and data-URI embedding, then rasterizes every page. Run it until it passes.

## Verify before delivery

- Publish the PDF with `PublishFile`, then call `CheckDocument` with its published id and a question about what the workflow says to check: it renders each page and looks at it. Do it before returning a link.

- Preserve the requested page size, reading order and structure. If extraction misses content from a source, inspect the source rather than inventing what belongs there.
