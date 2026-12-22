-- The teammate every profile starts with was named "Primary", which is its role; its name is Atlas.
-- One the user renamed keeps their name, and so does a profile that already has an Atlas.
UPDATE sessions SET title = 'Atlas'
WHERE title = 'Primary' AND title_source = 'derived' AND id IN (
    SELECT session_id FROM teammates
    WHERE is_primary = 1 AND deleted = 0 AND name = 'Primary'
) AND NOT EXISTS (SELECT 1 FROM teammates WHERE deleted = 0 AND lower(name) = 'atlas');

UPDATE teammates SET name = 'Atlas'
WHERE is_primary = 1 AND deleted = 0 AND name = 'Primary'
AND NOT EXISTS (SELECT 1 FROM teammates AS other WHERE other.deleted = 0 AND lower(other.name) = 'atlas');
