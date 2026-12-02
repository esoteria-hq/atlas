-- A write-up's parts name the person Atlas works for "user" (.scratch/instructions-rewrite/spec.md,
-- What changes 3): a meeting's promises keep "user" for the user's own, and each keeps the
-- condition or hedge it was made with. Each risk says its basis: raised in the meeting, with the
-- words, or Atlas's own reading; a risk kept before said neither, so it reads as Atlas's. The
-- kept wake-up for a written-up meeting carries the same parts and changes with them.
CREATE TABLE meeting_promises_named (
    write_up_id TEXT NOT NULL REFERENCES briefs (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    meeting_id TEXT NOT NULL REFERENCES meetings (id) ON DELETE CASCADE,
    whose TEXT NOT NULL CHECK (whose IN ('user', 'theirs', 'unclear')),
    -- Who the other side of it is, as the write-up names them.
    who TEXT NOT NULL DEFAULT '',
    task TEXT NOT NULL,
    quote TEXT NOT NULL,
    -- A condition or hedge as said ("if legal signs off"); NULL for a firm promise.
    condition TEXT,
    -- As said: a YYYY-MM-DD day, or the words ("next week").
    due TEXT,
    doer TEXT CHECK (doer IN ('atlas', 'you')),
    needs TEXT,
    commitment_id TEXT REFERENCES commitments (id),
    task_id TEXT REFERENCES tasks (id) ON DELETE SET NULL,
    PRIMARY KEY (write_up_id, position)
);

INSERT INTO meeting_promises_named (
    write_up_id, position, meeting_id, whose, who, task, quote, condition, due, doer, needs,
    commitment_id, task_id
)
SELECT
    write_up_id, position, meeting_id, CASE whose WHEN 'rep' THEN 'user' ELSE whose END, who,
    task, quote, NULL, due, doer, needs, commitment_id, task_id
FROM meeting_promises;

DROP TABLE meeting_promises;
ALTER TABLE meeting_promises_named RENAME TO meeting_promises;
CREATE INDEX meeting_promises_by_meeting ON meeting_promises (meeting_id);

UPDATE write_up_parts SET risks = (
    SELECT json_group_array(
        CASE WHEN risk.type = 'text'
            THEN json_object('text', risk.value, 'basis', 'inferred', 'quote', NULL)
            ELSE json(risk.value) END
    )
    FROM (SELECT type, value FROM json_each(write_up_parts.risks) ORDER BY key) AS risk
)
WHERE json_valid(risks);

UPDATE proactive_observations SET context_json = json_set(
    context_json,
    '$.validated_parts.promises',
    json((
        SELECT json_group_array(json_set(
            json(promise.value),
            '$.whose',
            CASE json_extract(promise.value, '$.whose')
                WHEN 'rep' THEN 'user' ELSE json_extract(promise.value, '$.whose') END,
            '$.condition',
            json_extract(promise.value, '$.condition')
        ))
        FROM (
            SELECT value FROM json_each(context_json, '$.validated_parts.promises') ORDER BY key
        ) AS promise
    )),
    '$.validated_parts.risks',
    json((
        SELECT json_group_array(
            CASE WHEN risk.type = 'text'
                THEN json_object('text', risk.value, 'basis', 'inferred', 'quote', NULL)
                ELSE json(risk.value) END
        )
        FROM (
            SELECT type, value FROM json_each(context_json, '$.validated_parts.risks') ORDER BY key
        ) AS risk
    ))
)
WHERE source = 'atlas.meeting' AND json_type(context_json, '$.validated_parts') = 'object';
