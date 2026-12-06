-- Who chose a chat's work area: the user, starting it from an area page, or Atlas, by its own
-- rules. Written with the area in its one move (`chat_lifecycles.WORK_AREAS`), so it is set once
-- too. NULL for a chat with no area, and for every chat placed before this, read as Atlas's.
ALTER TABLE sessions ADD COLUMN area_from TEXT CHECK (area_from IN ('user', 'atlas'));
