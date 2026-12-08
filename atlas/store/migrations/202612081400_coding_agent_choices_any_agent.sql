-- Allow any non-atlas coding agent id (built-in open-source harnesses such as `pi` and custom ACP
-- harnesses `acp:<slug>`) to be stored as default or with a remembered run place.

CREATE TABLE coding_agent_choices_rebuilt (
    agent TEXT PRIMARY KEY CHECK (length(agent) > 0 AND agent != 'atlas'),
    place TEXT CHECK (place IN ('cloud_computer', 'mac')),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    chosen_at REAL NOT NULL
);

INSERT INTO coding_agent_choices_rebuilt (rowid, agent, place, is_default, chosen_at)
SELECT rowid, agent, place, is_default, chosen_at FROM coding_agent_choices;

DROP TABLE coding_agent_choices;
ALTER TABLE coding_agent_choices_rebuilt RENAME TO coding_agent_choices;
