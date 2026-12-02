-- Each LinkedIn connections file the rep handed Atlas (atlas/store/linkedin_files.py): its name,
-- how many connections it held, when it was first and last read (a large file comes in parts),
-- and the newest company the Rolodex knew before it, so a connection at a company the file itself
-- made never counts as one the Rolodex knew.
CREATE TABLE linkedin_files (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    connections INTEGER NOT NULL,
    known_companies_upto INTEGER NOT NULL,
    started_at REAL NOT NULL,
    read_at REAL NOT NULL
);
