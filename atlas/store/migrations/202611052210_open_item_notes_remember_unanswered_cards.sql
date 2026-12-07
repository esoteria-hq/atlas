-- Every card Atlas brought that went unanswered is remembered on its Open item's Decisions asked:
-- when it ended and what kind of card it was (question, ready to approve, stuck), beside
-- not_responded, which the release before still reads.
ALTER TABLE open_item_notes ADD COLUMN unanswered_at REAL;
ALTER TABLE open_item_notes ADD COLUMN card_kind TEXT;
