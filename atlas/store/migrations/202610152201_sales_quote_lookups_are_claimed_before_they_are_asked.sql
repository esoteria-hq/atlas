-- A lookup inside a Sales quote claims room on the quote's line before Atlas asks the supplier
-- (atlas/store/sales_quotes.py), so lookups at once (a task's Subagents) together never pass the
-- line's most. asking: in flight, counting `asked` (a lookup one, a search page its size) against
-- the line. answered: the supplier answered, its records charged (a miss: none). uncharged: the
-- answer was lost (timed out, cut off, failing on the supplier's side, or the engine stopped
-- meanwhile), or came back once the quote could no longer take it: never charged, which Esoteria
-- absorbs. Every lookup before this was answered.
ALTER TABLE sales_quote_lookups ADD COLUMN outcome TEXT NOT NULL DEFAULT 'answered'
    CHECK (outcome IN ('asking', 'answered', 'uncharged'));
ALTER TABLE sales_quote_lookups ADD COLUMN asked INTEGER NOT NULL DEFAULT 0 CHECK (asked >= 0);
