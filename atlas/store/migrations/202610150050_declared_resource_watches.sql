-- Exact declared free reads retain selection revisions and server-verified completion provenance.
CREATE TABLE declared_resource_watches (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    capability TEXT NOT NULL,
    resource TEXT NOT NULL,
    revision TEXT NOT NULL,
    grants TEXT NOT NULL,
    owner_task_id TEXT,
    owner_call_id TEXT,
    proof_json TEXT NOT NULL,
    PRIMARY KEY(connection_id,capability,resource)
);
