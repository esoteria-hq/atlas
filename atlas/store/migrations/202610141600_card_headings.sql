-- A card's heading: one line Atlas wrote of what it does and why ("Reply to Priya to lock in the
-- $30k pilot"), checked before it is kept; null when Atlas gave none, and the card then says what
-- it does from its own fields.
ALTER TABLE approvals ADD COLUMN heading TEXT;
