-- The routines saved before a routine was written by the writing-routines skill, each rewritten
-- once into the four fields by that skill with a model as the engine runs (`api.routine_rewrites`,
-- .scratch/routines-rework/issues/09-every-existing-routine-rewritten.md). No model runs in a
-- migration, so this only lists them. Built-in briefs keep their own path and deleted routines
-- stay as they are; a routine saved from now on is written by the skill, so is never listed.
CREATE TABLE routine_rewrites (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    -- Failed tries so far; one that keeps failing stops being tried (`routine_rewrites.MOST_TRIES`).
    tries INTEGER NOT NULL DEFAULT 0 CHECK (tries >= 0),
    -- When it was settled, rewritten or kept as it was; NULL while it waits.
    finished_at REAL,
    outcome TEXT CHECK (outcome IN ('rewritten', 'kept')),
    CHECK ((finished_at IS NULL) = (outcome IS NULL))
);

INSERT INTO routine_rewrites (routine_id)
SELECT id FROM routines WHERE deleted = 0 AND id NOT LIKE 'brief:%';
