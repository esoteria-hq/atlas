-- The LLM wiki: a page for each person and company the rep's documents name with a link to
-- someone or something else, each line naming the file it came from (.scratch/llm-wiki/spec.md,
-- What the wiki holds; docs/adr/2026-10-10-the-llm-wiki-is-people-and-companies-beside-the-rolodex.md).
-- Information about files, never the files. Times are Unix seconds (REAL). Ids are short random
-- strings with a kind prefix (w_ a page, f_ a file); the rest are rowids. The wiki never writes
-- the Rolodex: a page keeps a Rolodex id only as a hint.

CREATE TABLE llm_wiki_pages (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('person', 'company')),
    name TEXT NOT NULL,
    -- A person's email as a document wrote it (lowercase): the evidence that matches them.
    email TEXT,
    -- A company's web address as a bare domain (acme.com).
    website TEXT,
    -- The Rolodex person or company this page is thought to be: a hint, never the match itself.
    rolodex_id TEXT,
    -- No line about it stands and no standing line points at it.
    hidden INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
    -- The page this one was merged into; it then shows nowhere.
    folded_into TEXT REFERENCES llm_wiki_pages (id),
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX llm_wiki_pages_by_email ON llm_wiki_pages (email) WHERE email IS NOT NULL;
CREATE INDEX llm_wiki_pages_by_website ON llm_wiki_pages (website) WHERE website IS NOT NULL;

-- Every name a page has been called, its own name included, with the name folded (lowercase,
-- no accents or punctuation) for matching.
CREATE TABLE llm_wiki_names (
    page_id TEXT NOT NULL REFERENCES llm_wiki_pages (id),
    name TEXT NOT NULL,
    folded TEXT NOT NULL,
    PRIMARY KEY (page_id, folded)
);

CREATE INDEX llm_wiki_names_by_folded ON llm_wiki_names (folded);

-- Information about a file in the rep's Desktop, Documents, Downloads or iCloud Drive, per
-- Device: never the file.
CREATE TABLE llm_wiki_files (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES devices (id),
    -- As the rep sees it: ~/Desktop/Acme_orgchart.pdf.
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    -- When it last changed, on the Mac's clock.
    changed_at REAL NOT NULL,
    -- SHA-256 of its contents, worked out on the Mac.
    fingerprint TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('listed', 'read', 'skipped', 'gone', 'failed')),
    why_skipped TEXT CHECK (why_skipped IN (
        'code_folder', 'kind_of_file', 'too_big', 'too_long', 'not_english', 'personal',
        'book_or_paper', 'template', 'invoice', 'not_work', 'names_no_one'
    )),
    -- What went wrong reading it, when it failed.
    problem TEXT,
    first_seen REAL NOT NULL,
    last_read REAL
);

-- One file at a place on a Device; a file gone from it leaves the place free.
CREATE UNIQUE INDEX llm_wiki_files_by_path ON llm_wiki_files (device_id, path)
    WHERE state != 'gone';
CREATE INDEX llm_wiki_files_by_fingerprint ON llm_wiki_files (fingerprint);

-- What a page says: who they are, whom they're connected to (a link, pointing at another page
-- or a Rolodex record) and what documents say about them, each from a file or the rep's word.
CREATE TABLE llm_wiki_lines (
    id INTEGER PRIMARY KEY,
    page_id TEXT NOT NULL REFERENCES llm_wiki_pages (id),
    section TEXT NOT NULL CHECK (section IN ('who', 'connected', 'said')),
    text TEXT NOT NULL,
    -- For a link: what it points at and the link in words ("reports to", "works at").
    link_page_id TEXT REFERENCES llm_wiki_pages (id),
    link_rolodex_id TEXT,
    link_words TEXT,
    -- The document's words it came from.
    quote TEXT NOT NULL DEFAULT '',
    -- The file it came from; NULL for the rep's word.
    file_id TEXT REFERENCES llm_wiki_files (id),
    -- The document's own date.
    document_date REAL,
    written_at REAL NOT NULL,
    -- current; replaced by a newer version of its file; corrected by the rep's word; from a
    -- file that's gone; forgotten by the rep. Current and file gone stand: they show.
    status TEXT NOT NULL DEFAULT 'current' CHECK (status IN (
        'current', 'replaced', 'corrected', 'file_gone', 'forgotten'
    )),
    -- The line the rep's word corrected.
    corrects INTEGER REFERENCES llm_wiki_lines (id),
    CHECK ((link_words IS NULL) = (link_page_id IS NULL AND link_rolodex_id IS NULL))
);

CREATE INDEX llm_wiki_lines_by_page ON llm_wiki_lines (page_id, status);
CREATE INDEX llm_wiki_lines_by_link ON llm_wiki_lines (link_page_id)
    WHERE link_page_id IS NOT NULL;
CREATE INDEX llm_wiki_lines_by_rolodex_link ON llm_wiki_lines (link_rolodex_id)
    WHERE link_rolodex_id IS NOT NULL;
CREATE INDEX llm_wiki_lines_by_file ON llm_wiki_lines (file_id) WHERE file_id IS NOT NULL;

-- Karpathy's log, as rows: what happened to the wiki, to which page or file, in which reading.
CREATE TABLE llm_wiki_log (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    what TEXT NOT NULL CHECK (what IN (
        'read', 'skipped', 'failed', 'page_made', 'page_changed', 'merged', 'merge_undone',
        'line_forgotten', 'tidied'
    )),
    page_id TEXT,
    file_id TEXT,
    run_id TEXT,
    detail TEXT NOT NULL DEFAULT ''
);

CREATE INDEX llm_wiki_log_by_time ON llm_wiki_log (at);

-- Two pages that look like one, and what the rep said; `moved` (JSON) is what a merge moved,
-- for undo.
CREATE TABLE llm_wiki_merges (
    id INTEGER PRIMARY KEY,
    kept_id TEXT NOT NULL REFERENCES llm_wiki_pages (id),
    folded_id TEXT NOT NULL REFERENCES llm_wiki_pages (id),
    why TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('suggested', 'done', 'refused', 'undone')),
    moved TEXT,
    created_at REAL NOT NULL,
    changed_at REAL NOT NULL
);

CREATE INDEX llm_wiki_merges_by_page ON llm_wiki_merges (kept_id, folded_id);

-- How far reading has got on each Device.
CREATE TABLE llm_wiki_reading (
    device_id TEXT PRIMARY KEY REFERENCES devices (id),
    first_fill_started REAL,
    -- How far back the first fill goes, and how far back it has reached; it reads newest first.
    reads_back_to REAL,
    reached REAL,
    first_fill_done INTEGER NOT NULL DEFAULT 0 CHECK (first_fill_done IN (0, 1)),
    -- When reading last looked for new and changed files.
    last_check REAL,
    -- The day the spend is for (YYYY-MM-DD, as the reading counts days) and the AI spend on it.
    spend_day TEXT,
    spent_usd REAL NOT NULL DEFAULT 0,
    -- The last problem reading, in the rep's words; NULL once a reading goes through.
    problem TEXT
);
