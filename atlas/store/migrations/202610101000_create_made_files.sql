-- Files Atlas made in the rep's Google Drive. Edits to one run without a card while nobody but
-- the rep can see it; Drive itself says whether anyone else can. Times are Unix seconds (REAL).

CREATE TABLE made_files (
    connection_id TEXT NOT NULL,
    file_id TEXT NOT NULL,
    made_at REAL NOT NULL,
    PRIMARY KEY (connection_id, file_id)
);
