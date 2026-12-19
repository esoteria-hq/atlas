CREATE TABLE coding_agent_choices_new (
    agent TEXT PRIMARY KEY CHECK (length(agent) > 0),
    place TEXT CHECK (place IN ('cloud_computer', 'mac')),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    chosen_at REAL NOT NULL
);

INSERT INTO coding_agent_choices_new (agent, place, is_default, chosen_at)
SELECT agent, place, is_default, chosen_at FROM coding_agent_choices;

DROP TABLE coding_agent_choices;
ALTER TABLE coding_agent_choices_new RENAME TO coding_agent_choices;
