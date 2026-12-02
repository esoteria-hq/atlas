# Word documents

- Atlas builds a Word document with `WriteDocument` (the `docx` skill). For what it can't express, use the generator route below. In the terminal, run generator scripts with `/opt/cloud-computer/document-runtime/bin/python`, which has python-docx, openpyxl, python-pptx, pypdf, reportlab and Pillow.

- A Word document (`.docx`, or a `.dotx` template) is generated with the preinstalled `python-docx` library from a generator script. Change the generator and regenerate the file, never the binary directly.

## Read what the task needs

- Read the [visual guide](document/references/visual.md) for design and structure, and the shared [prose guide](prose.md) (missing) for what the words say. A Word document is mostly text, so read both.

- Read the shared [Markdown guide](markdown.md) (missing) for tables, lists and emphasis.

- Read the [editing guide](document/references/editing.md) before you change an existing or uploaded file, work with tracked changes or comments, extract content or convert a legacy `.doc`.

- Read the shared [map guide](maps.md) (missing) when the document shows a place or a map, and use the bundled map runtime it names.

## Build real structure

- Set a non-empty `document.core_properties.title`. Give the file a human-readable filename and a visible title.

- Never fake structure:
  - Use real list numbering, never a typed bullet character.
  - Use real heading styles for anything a table of contents must find.
  - Draw a horizontal rule as a paragraph bottom border, never as a one-row table.
  - Start a new paragraph instead of putting a line break inside a run.

- Put tabular information in real tables with readable headers and stable alignment.

## Check every page

- Publish the document with `PublishFile`, then call `CheckDocument` with its published id and a question about its layout: it renders each page and looks at it. Do it before you return a link.

- Look for broken page breaks, headers, tables, images and characters that failed to render, using the [artifact verification guide](verification.md) (missing). Reopen the saved file to confirm its structure.
