-- Atlas's own words name the ask tools for the user, as 202610161803 renamed everything else that
-- names them: `ask_rep` is `ask_user` and `browser_ask_rep` is `browser_ask_user` where they stand
-- as names (after a space, quote, backtick, bracket or line break, or at the start); words that
-- merely hold one ("task_report") stay. 1803 left every user-role message and every task's
-- instruction alone,
-- which also left the ones Atlas wrote itself naming the old tools. Renamed here:
-- - user-role messages marked as Atlas's own (`display_metadata.from_atlas`);
-- - the message that starts a task in a routine's run or a wake-up (a session whose source is job
--   or event), which Atlas built from the routine or the change it noticed. A card's discussion
--   runs as a job but is the user's own chat (`surface` 'chat'), and an answer the user typed in a
--   run's session is no task's first message, so neither is touched;
-- - the instruction of those same tasks and of every Subagent's task (its assignment, written by
--   the agent that assigned it).
-- The user's typed words, a chat's or Compose's request included, stay as they were.

CREATE TEMP TABLE atlas_written_messages AS
SELECT m.id FROM messages m
WHERE m.role = 'user' AND m.summary = 0
  AND (
      (json_valid(m.display_metadata) AND json_extract(m.display_metadata, '$.from_atlas') = 1)
      OR m.id IN (
          SELECT t.message_id FROM tasks t JOIN sessions s ON s.id = t.session_id
          WHERE s.source IN ('job', 'event') AND coalesce(s.surface, '') <> 'chat'
      )
  );

CREATE TEMP TABLE atlas_written_tasks AS
SELECT t.id FROM tasks t JOIN sessions s ON s.id = t.session_id
WHERE t.parent_id IS NOT NULL
   OR (s.source IN ('job', 'event') AND coalesce(s.surface, '') <> 'chat')
   OR t.message_id IN (SELECT id FROM atlas_written_messages);

UPDATE messages
SET content = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || content, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    api_content = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || api_content, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE id IN (SELECT id FROM atlas_written_messages)
  AND (instr(content, 'ask_rep') > 0 OR instr(api_content, 'ask_rep') > 0);

UPDATE tasks
SET instruction = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || instruction, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE id IN (SELECT id FROM atlas_written_tasks) AND instr(instruction, 'ask_rep') > 0;

DROP TABLE atlas_written_messages;

DROP TABLE atlas_written_tasks;
