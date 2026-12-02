-- An allowed Auto Review card of a call that runs only inside Atlas's run (a Subagent launch, a
-- routine or a skill saved) lets that exact call pass review once when the run makes it again;
-- when it did (auto_review_blocks.use_allowance). NULL while unused.
ALTER TABLE auto_review_blocks ADD COLUMN allowance_used_at REAL;
