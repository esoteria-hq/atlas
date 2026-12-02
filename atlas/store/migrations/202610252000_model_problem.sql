-- Why Atlas's AI model can't be called for anyone right now (its key missing or refused, its
-- account out of credit), since when, and when held work last tried it again; no row while it
-- works (atlas/store/model_holds.py).
CREATE TABLE model_problem (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    problem TEXT NOT NULL,
    since REAL NOT NULL,
    tried_at REAL NOT NULL
);
