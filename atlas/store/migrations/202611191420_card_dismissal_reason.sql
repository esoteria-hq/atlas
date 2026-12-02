-- The user's reason on a Dismiss of a card of Atlas's own work, given in the few seconds after it
-- (.scratch/proactivity-lessons/spec.md, The reason on a dismiss; ESO-156): what the Lessons
-- review reads beside the card's fate. Null when they gave none. `withdrawn_reason` stays Atlas's.
ALTER TABLE card_dismissals ADD COLUMN reason TEXT
    CHECK (reason IS NULL OR reason IN ('not_useful', 'already_handled', 'wrong_time', 'stop_bringing'));
