-- Checks and PDF previews belong to immutable Published file versions, not conversations.
CREATE TABLE document_checks (
    file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    verification TEXT NOT NULL,
    preview_digest TEXT
);
