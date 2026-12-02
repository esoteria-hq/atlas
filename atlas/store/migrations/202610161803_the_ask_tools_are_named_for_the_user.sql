-- The ask tools are named for the user: `ask_rep` is `ask_user` and `browser_ask_rep` is
-- `browser_ask_user` (.scratch/instructions-rewrite/issues/03-rename-sweep.md). Everything stored
-- that names them is renamed here, so nothing reads the old names again: each session's pinned
-- tools and catalog, a transcript's calls (a bridged tool_call's target too), its tool results
-- and Atlas's own words in it, the steps a waiting question is read from and their receipts,
-- checkpoints, to-do lists, Notepad pages, kept results, stuck cards, routines (with their
-- cards, automation scope, memory and proposals), sessions' own instructions and skill drafts.
-- A name stands as a name after a space, quote, backtick, bracket or line break, or at the start;
-- words that merely hold it ("task_report") are left alone. The user's own messages are theirs and
-- stay as typed.
--
-- Pinned tool lists are stored in frozen_texts under the SHA-256 of their text, which SQL can't
-- compute: a renamed list is stored under its old hash prefixed `ask-tools-renamed:` (a key no
-- SHA-256 hex digest can take) and the session points at it. The next run rebuilds every
-- session's prompt and tools anyway, under a new `prompt.PROMPT_VERSION`, and pins the renamed
-- tools from these lists.
--
-- A routine's memory is keyed by a hash of its definition, which renaming a listed tool changes:
-- its memory and its cards' keys are cleared, so its next run adopts them again under the new key
-- (`routine_memory.ensure`), from the cards' definitions renamed alike.


CREATE TEMP TABLE renamed_frozen AS
SELECT hash FROM frozen_texts
WHERE instr(text, 'ask_rep') > 0
  AND hash IN (
      SELECT tools_hash FROM sessions WHERE tools_hash IS NOT NULL
      UNION SELECT tool_catalog_hash FROM sessions WHERE tool_catalog_hash IS NOT NULL
  );

INSERT OR IGNORE INTO frozen_texts (hash, text)
SELECT 'ask-tools-renamed:' || hash, substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || text, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
FROM frozen_texts WHERE hash IN (SELECT hash FROM renamed_frozen);

UPDATE sessions SET tools_hash = 'ask-tools-renamed:' || tools_hash
WHERE tools_hash IN (SELECT hash FROM renamed_frozen);

UPDATE sessions SET tool_catalog_hash = 'ask-tools-renamed:' || tool_catalog_hash
WHERE tool_catalog_hash IN (SELECT hash FROM renamed_frozen);

DELETE FROM frozen_texts
WHERE hash IN (SELECT hash FROM renamed_frozen)
  AND NOT EXISTS (
      SELECT 1 FROM sessions
      WHERE system_prompt_hash = frozen_texts.hash OR tools_hash = frozen_texts.hash
         OR tool_catalog_hash = frozen_texts.hash
  );

DROP TABLE renamed_frozen;

UPDATE messages
SET tool_name = CASE tool_name
    WHEN 'ask_rep' THEN 'ask_user'
    WHEN 'browser_ask_rep' THEN 'browser_ask_user'
    ELSE tool_name END
WHERE tool_name IN ('ask_rep', 'browser_ask_rep');

UPDATE task_steps
SET name = CASE name
    WHEN 'ask_rep' THEN 'ask_user'
    WHEN 'browser_ask_rep' THEN 'browser_ask_user'
    ELSE name END
WHERE name IN ('ask_rep', 'browser_ask_rep');

CREATE TEMP TABLE renamed_routines AS
SELECT id FROM routines
WHERE instr(instruction, 'ask_rep') > 0 OR instr(requirements_json, 'ask_rep') > 0
   OR instr(monitoring_json, 'ask_rep') > 0 OR instr(workflow_json, 'ask_rep') > 0;

UPDATE messages
SET tool_calls = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || tool_calls, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(tool_calls, 'ask_rep') > 0);

UPDATE messages
SET content = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || content, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    api_content = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || api_content, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(content, 'ask_rep') > 0 OR instr(api_content, 'ask_rep') > 0) AND (role <> 'user' OR summary = 1);

UPDATE task_steps
SET arguments = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || arguments, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    output = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || output, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(arguments, 'ask_rep') > 0 OR instr(output, 'ask_rep') > 0);

UPDATE task_step_receipts
SET receipt = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || receipt, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    original_output = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || original_output, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(receipt, 'ask_rep') > 0 OR instr(original_output, 'ask_rep') > 0);

UPDATE task_checkpoints
SET body = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || body, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(body, 'ask_rep') > 0);

UPDATE task_todos
SET items_json = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || items_json, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(items_json, 'ask_rep') > 0);

UPDATE task_sources
SET content = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || content, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(content, 'ask_rep') > 0);

UPDATE notepad_pages
SET text = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || text, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(text, 'ask_rep') > 0);

UPDATE stuck_cards
SET reason = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || reason, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(reason, 'ask_rep') > 0);

UPDATE tasks
SET result = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || result, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(result, 'ask_rep') > 0);

UPDATE sessions
SET instructions = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || instructions, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(instructions, 'ask_rep') > 0);

UPDATE demonstrations
SET draft = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || draft, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    proposal_content = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || proposal_content, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(draft, 'ask_rep') > 0 OR instr(proposal_content, 'ask_rep') > 0);

UPDATE routines
SET instruction = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || instruction, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    requirements_json = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || requirements_json, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    monitoring_json = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || monitoring_json, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    workflow_json = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || workflow_json, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(instruction, 'ask_rep') > 0 OR instr(requirements_json, 'ask_rep') > 0 OR instr(monitoring_json, 'ask_rep') > 0 OR instr(workflow_json, 'ask_rep') > 0);

UPDATE routine_automation
SET scope_json = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || scope_json, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(scope_json, 'ask_rep') > 0);

UPDATE routine_memory
SET previous_result = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || previous_result, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(previous_result, 'ask_rep') > 0);

UPDATE routine_proposals
SET definition = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || definition, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2),
    previous = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || previous, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(definition, 'ask_rep') > 0 OR instr(previous, 'ask_rep') > 0);

UPDATE execution_cards
SET definition_json = substr(replace(replace(replace(replace(replace(replace(replace(replace(' ' || definition_json, 'browser_ask_rep', 'browser_ask_user'), ' ask_rep', ' ask_user'), '"ask_rep', '"ask_user'), '`ask_rep', '`ask_user'), '(ask_rep', '(ask_user'), '''ask_rep', '''ask_user'), '[ask_rep', '[ask_user'), char(10) || 'ask_rep', char(10) || 'ask_user'), 2)
WHERE (instr(definition_json, 'ask_rep') > 0);


UPDATE execution_cards SET memory_scope = ''
WHERE routine_id IN (SELECT id FROM renamed_routines);

UPDATE routine_memory SET scope = ''
WHERE routine_id IN (SELECT id FROM renamed_routines);

DROP TABLE renamed_routines;
