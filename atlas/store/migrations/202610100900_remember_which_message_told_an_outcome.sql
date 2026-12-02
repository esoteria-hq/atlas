-- The rep message an approval card's outcome went to the model with, so that when an edit or
-- regenerate takes that message out of the conversation, the outcome is told again.
ALTER TABLE approvals ADD COLUMN reported_in INTEGER;
