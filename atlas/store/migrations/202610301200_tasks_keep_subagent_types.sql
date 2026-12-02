-- A Subagent's type, the title Atlas gave it and whether it was started readonly (.scratch/grokbot-subagents/spec.md); a task
-- no agent assigned has neither.
ALTER TABLE tasks ADD COLUMN subagent_type TEXT
    CHECK (subagent_type IN (
        'executor', 'knowledgeWork', 'computerUse', 'userComputerUse', 'watchVideo', 'videoReview'
    ));
ALTER TABLE tasks ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE tasks ADD COLUMN readonly INTEGER NOT NULL DEFAULT 0 CHECK (readonly IN (0, 1));
