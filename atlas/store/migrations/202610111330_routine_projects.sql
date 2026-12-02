-- Explicit standing Project authority is copied into each routine/event occurrence.
CREATE TABLE routine_projects (
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    PRIMARY KEY(routine_id, project_id)
);
