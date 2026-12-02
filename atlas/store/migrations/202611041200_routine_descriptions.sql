-- What each routine does, said to the user in plain words: what Routines, a Routine card and the
-- routine's panel show, apart from the instruction Atlas wrote for its runs, which the app never
-- shows (.scratch/verification-2026-11-03/issues/73-routine-cards-in-the-users-words.md). A save
-- that gives none keeps it while the instruction stays, and clears it when the instruction
-- changed. A routine with none has one written once by the side model as the engine runs
-- (`api.routine_descriptions`), since no model runs in a migration: every routine saved before
-- this, and any saved since without one. `description_tries` counts its failed writes.
ALTER TABLE routines ADD COLUMN description TEXT;
ALTER TABLE routines ADD COLUMN description_tries INTEGER NOT NULL DEFAULT 0
    CHECK (description_tries >= 0);
