-- Canonicalize legacy email alias sources, drop non-source round/connection.ready entries,
-- repair orphaned routine links on merged items, and clear stale closed-item escalations.

UPDATE open_items
SET sources_json = COALESCE(
    (
        WITH expanded AS (
            SELECT
                e.key AS ord,
                CASE
                    WHEN LOWER(COALESCE(json_extract(e.value, '$.source'), '')) IN ('email', 'mail', 'gmail', 'outlook')
                         AND EXISTS (
                             SELECT 1 FROM connections c
                             WHERE LOWER(c.address) = LOWER(COALESCE(json_extract(e.value, '$.connection_id'), ''))
                         )
                    THEN 'mail.thread'
                    ELSE json_extract(e.value, '$.source')
                END AS src,
                CASE
                    WHEN LOWER(COALESCE(json_extract(e.value, '$.source'), '')) IN ('email', 'mail', 'gmail', 'outlook')
                         AND EXISTS (
                             SELECT 1 FROM connections c
                             WHERE LOWER(c.address) = LOWER(COALESCE(json_extract(e.value, '$.connection_id'), ''))
                         )
                    THEN (
                        SELECT c.id FROM connections c
                        WHERE LOWER(c.address) = LOWER(COALESCE(json_extract(e.value, '$.connection_id'), ''))
                        LIMIT 1
                    )
                    ELSE json_extract(e.value, '$.connection_id')
                END AS conn_id,
                json_extract(e.value, '$.resource') AS res,
                e.value AS raw_val
            FROM json_each(open_items.sources_json) e
            WHERE COALESCE(json_extract(e.value, '$.source'), '') NOT IN ('atlas.round', 'connection.ready')
        ),
        deduped AS (
            SELECT
                MIN(ord) AS first_ord,
                src,
                conn_id,
                res,
                json_set(raw_val, '$.source', src, '$.connection_id', conn_id) AS clean_val
            FROM expanded
            GROUP BY src, conn_id, res
        )
        SELECT json_group_array(json(clean_val))
        FROM (SELECT clean_val FROM deduped ORDER BY first_ord)
    ),
    '[]'
)
WHERE sources_json LIKE '%"email"%'
   OR sources_json LIKE '%"mail"%'
   OR sources_json LIKE '%"gmail"%'
   OR sources_json LIKE '%"outlook"%'
   OR sources_json LIKE '%"atlas.round"%'
   OR sources_json LIKE '%"connection.ready"%';

INSERT OR IGNORE INTO open_item_routines(item_id, routine_id, created_at)
SELECT TRIM(SUBSTR(i.inactive_reason, 13)), r.routine_id, r.created_at
FROM open_item_routines r
JOIN open_items i ON i.id = r.item_id
JOIN open_items target ON target.id = TRIM(SUBSTR(i.inactive_reason, 13))
WHERE i.status = 'dropped'
  AND i.inactive_reason LIKE 'merged into %'
  AND target.status = 'open'
  AND r.stopped_at IS NULL;

DELETE FROM open_item_routines
WHERE stopped_at IS NULL
  AND item_id IN (
      SELECT i.id FROM open_items i
      JOIN open_items target ON target.id = TRIM(SUBSTR(i.inactive_reason, 13))
      WHERE i.status = 'dropped'
        AND i.inactive_reason LIKE 'merged into %'
        AND target.status = 'open'
  );

UPDATE open_item_watch_health
SET escalated_at = NULL, escalation_reason = ''
WHERE escalated_at IS NOT NULL
  AND item_id IN (SELECT id FROM open_items WHERE status != 'open');
