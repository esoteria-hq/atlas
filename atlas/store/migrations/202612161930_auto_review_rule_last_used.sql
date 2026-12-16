-- Track when each Auto Review rule last matched so full Allow-automatically lists can evict
-- stale rules older than 7 days (LRU) without touching recently used or Ask-first rules.
ALTER TABLE auto_review_rules ADD COLUMN last_used_at REAL;
