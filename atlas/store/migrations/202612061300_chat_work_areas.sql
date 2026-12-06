-- The work area a chat belongs to, set once (`chat_lifecycles.WORK_AREAS`), and the starter it was
-- started with (a skill's id); both NULL for a chat started anywhere else. What the chat's tasks,
-- cards, files and documents are reads the area through their session.
ALTER TABLE sessions ADD COLUMN area TEXT
    CHECK (area IN ('make', 'sales', 'marketing', 'finance', 'operations'));
ALTER TABLE sessions ADD COLUMN starter TEXT;
