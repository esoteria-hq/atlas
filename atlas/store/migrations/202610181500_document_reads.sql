-- When the rep first opened a document that is a file Atlas made outside a chat (a routine's
-- report), by the published file's id. A brief keeps its own read stamp; a chat's document is read
-- from when it was made.
CREATE TABLE document_reads (
    file_id TEXT PRIMARY KEY,
    read_at REAL NOT NULL
);
