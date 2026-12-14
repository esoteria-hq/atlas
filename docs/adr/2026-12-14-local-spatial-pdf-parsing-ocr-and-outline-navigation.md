# Local spatial PDF parsing, CPU OCR, and native PDF outline navigation

Status: accepted (2026-12-14).

Atlas previously extracted PDFs with flat `pypdf` (`page.extract_text()`), sent every scanned page
to the vision LLM (`look_at`, capped at 20 pages per read), and truncated long PDFs to 30,000
characters (start and end only) with no Table of Contents for pages in the middle.

## Decision

- **Spatial PDF extraction with LiteParse (`atlas/integrations/file_parse.py`):** Replace flat
  `pypdf` as the primary PDF parser with `liteparse` (`>=2.23.4,<3`, Apache-2.0, zero Python
  runtime dependencies, native PyO3 wheels across macOS, Linux, and Windows, 0 copyleft across 373
  bundled crates). Use `output_format="text"` (spatial layout) rather than `output_format="markdown"`,
  which misclassified borderless financial tables in benchmarks (`0/20` vs `20/20` aligned rows).
  Fall back cleanly to `pypdf` if LiteParse raises a non-password, non-OOM error on malformed input.
- **Two-pass offline local CPU OCR with vision fallback (`atlas/ocr_models.py`,
  `atlas/integrations/file_text.py`, `atlas/tools/file_words.py`):** Always run Pass 1 with
  `ocr_enabled=False` so non-scanned PDFs stay offline, fast (`~46 ms`), and low-RAM (`~30 MiB`)
  without false-positive OCR on sparse pages. For scanned pages, `ocr_models.ensure_tessdata()`
  downloads pinned Apache-2.0 `eng.traineddata` (`15.4 MB`, exact byte length and SHA-256 verified)
  once into `paths.local_models_dir() / "tessdata"` outside the offline `file_parse` subprocess,
  and Pass 2 runs `file_text.ocr_pdf_pages()` inside the disposable `RLIMIT_DATA` subprocess with
  `ocr_failure_fatal=False`. Pages reaching `>= 16` non-whitespace characters and mean OCR
  confidence `>= 0.65` are accepted locally at $0; low-confidence scans (handwriting, stamps, charts)
  and offline runs fall back seamlessly to Atlas's existing vision `look_at` path.
- **Free native PDF outline navigation (`atlas/integrations/pdf_outline.py`):** Extract a compact
  hierarchical Table of Contents with exact 1-based page spans (`bookmarks` first via LiteParse
  `res.outline`, falling back to structural heading detection with repeating header/footer
  deduplication and breadth-first pruning capped at 60 entries). On multi-page or long PDFs when
  `pages` is omitted, emit `"outline"` as a top-level JSON field in `ReadConnectedFile`,
  `ReadMessageFile`, and Mac `Read` so `kept()`'s 30,000-character budget and line offsets stay
  untouched, and omit it on targeted `pages="X-Y"` follow-up reads.
- **Do not add PageIndex or Jevbox dependencies:** Deterministic bookmark/heading extraction
  delivers the navigation tree in `1.6 to 3.4 ms` at $0 (avoiding per-upload LLM indexing calls),
  and Atlas already searches connected drives directly without needing a standalone SpiceDB drive.

## Empirical Evidence (Linux x86_64, 32 cores, 5 alternating runs, 2026-12-14)

- **Cold 2 to 3 page native PDF:** `45.9 to 47.2 ms` with LiteParse vs `71.8 to 75.9 ms` with
  `pypdf` (36 to 38% faster, bound by Python module import time `21.5 ms` vs `49.6 ms`).
- **Financial table fidelity (20 rows, 5 empty-cell rows):** `20/20` aligned rows with LiteParse
  `output_format="text"` vs `0/20` with `pypdf` default.
- **Scanned 3-page legal PDF (200 DPI):** `389/389` words (100% recall, `16/16` key tokens, mean
  confidence `0.9554`) in `713.7 ms` cold (`~220 ms/page`, `155.8 MiB` peak RSS under
  `RLIMIT_DATA=1024 MiB`) vs `0` characters with `pypdf`.
- **Long 60-page PDF needle recovery (10 needles across bookmarked MSA and bookmark-less 10-K):**
  `0/10` recovered under 30,000-char start+end truncation vs `10/10` mapped and recovered in one
  targeted `pages="X-Y"` read with `94.9%` average token/character reduction (`92.2% to 96.6%`) at
  `1.59 to 3.39 ms` incremental outline overhead.

## Consequences

- `pyproject.toml` adds one wheel (`liteparse`, `11.6 to 13.9 MiB` per platform, zero transitive
  Python packages, Apache-2.0 / BSD / MIT only).
- Printed scanned PDFs are read locally at $0 once `eng.traineddata` is cached; handwriting and
  visual diagrams continue to use vision `look_at`.
- `file_parse.py` retains Linux `RLIMIT_DATA=1024 MiB` (do not switch to `RLIMIT_AS < 4 GiB`,
  which PDFium + Tesseract virtual address reservations exceed).
