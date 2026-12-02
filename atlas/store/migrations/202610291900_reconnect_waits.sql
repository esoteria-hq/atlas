-- A routine's run that can't go on until the user reconnects an account waits for it, the
-- connection's own stuck card telling the user once (.scratch/routines-rework/issues/
-- 08-failing-routines-fix-themselves.md). Each row is an account the run waits on. The account is
-- no foreign key: once it is removed, the run stops (`lost_access.resume`).
CREATE TABLE reconnect_waits (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    PRIMARY KEY (task_id, connection_id)
);
