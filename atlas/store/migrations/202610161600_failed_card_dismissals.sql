-- A card whose yes failed with nothing gone stays in front of the rep as a stuck card until they
-- Try again or Dismiss it (`store/failed_cards.py`); Dismiss is kept here, the card staying
-- `failed`, so What Atlas did still says it didn't go. Cards that failed before this were never
-- shown that way: they count as dismissed, so none comes back at once.
CREATE TABLE failed_card_dismissals (
 card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
 dismissed_at REAL NOT NULL
);
INSERT INTO failed_card_dismissals(card_id, dismissed_at)
 SELECT id, COALESCE(decided_at, created_at) FROM approvals WHERE status = 'failed';
