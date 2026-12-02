# Extract document evidence

- The bundled extractors turn a PDF, DOCX or XLSX file into text with source locations, so findings can cite where each fact came from. Each script prints its manifest JSON to stdout and writes its files to the output directory.

- Treat the file path as the source of truth. Do not assume the document's contents are already in context, and do not claim anything you did not extract or see on a rendered page.

## Choose output paths

- Bring the file over first with `CopyToCloudComputer` (its `from`: message_file_id or published_id) or `DownloadFile` (file_id); for plain reading, `ReadMessageFile` or `ReadConnectedFile` already gives the text page by page.

- Use explicit `$HOME` paths so root agents and subagents find the same files.

- Give every document and task its own output directory, such as `report-<slug-or-id>`. A shared path like `work/documents/report` lets one task overwrite another's evidence.

- Keep the extracted files until the answer is delivered, so every claim stays reproducible.

## PDF

- Extract text and chunks:

```sh
python3 scripts/extract_pdf.py (missing) \
  --input "$HOME/user/files/report.pdf" \
  --outdir "$HOME/documents/report-<slug-or-id>" \
  --chunk-chars 3500 \
  --overlap-chars 300
```

- Render pages when layout, tables, figures or scan quality matter:

```sh
python3 scripts/extract_pdf.py (missing) \
  --input "$HOME/user/files/report.pdf" \
  --outdir "$HOME/documents/report-<slug-or-id>" \
  --render-pages 1,3-5 \
  --dpi 180
```

- Without `--render-pages` the script picks pages to render itself, up to `--max-render-pages` (default 8).

- The output directory holds:
  - `manifest.json`
  - `pages.jsonl`
  - `chunks.jsonl`
  - `renders/page-XXXX.png` and `render_index.json` when pages were rendered

- When page layout matters, publish the file with `PublishFile`, then call `CheckDocument` with its published id and a question about its layout: it renders each page and looks at it.

## DOCX

```sh
python3 scripts/extract_docx.py (missing) \
  --input "$HOME/user/files/contract.docx" \
  --outdir "$HOME/documents/contract-<slug-or-id>" \
  --chunk-chars 3000 \
  --overlap-chars 250
```

- The output directory holds `manifest.json`, `segments.jsonl` and `chunks.jsonl`.

## XLSX

```sh
python3 scripts/extract_xlsx.py (missing) \
  --input "$HOME/user/files/finance.xlsx" \
  --outdir "$HOME/documents/finance-<slug-or-id>" \
  --chunk-chars 3000 \
  --overlap-chars 250
```

- Add `--sheet-names Summary,Q1` to extract only those sheets.

- The output directory holds `manifest.json`, `rows.jsonl` and `chunks.jsonl`.

## Check extractor dependencies

- Run this when an extractor might be unavailable:

```sh
python3 - <<'PY'
import importlib.util
for mod in ("fitz", "pdf2image", "docx", "openpyxl"):
    ok = importlib.util.find_spec(mod) is not None
    print(f"{mod}: {'ok' if ok else 'missing'}")
PY
```

- If a dependency is missing, report exactly what is unavailable and continue with the best remaining route, such as reading the file with `ReadMessageFile`.

## Cite the extracted evidence

- Give each finding an explicit reference to the source file or the extracted line:

```text
work/user/files/report.pdf#page=12
work/user/files/contract.docx#segment=14
work/user/files/finance.xlsx#sheet=Summary&row=22
work/documents/report-<slug-or-id>/pages.jsonl#line=38
work/documents/contract-<slug-or-id>/segments.jsonl#line=14
work/documents/finance-<slug-or-id>/rows.jsonl#line=22
work/documents/report-<slug-or-id>/renders/page-0012.png
```

- Note uncertainty from scans, missing tables or ambiguous passages beside the finding it affects.
