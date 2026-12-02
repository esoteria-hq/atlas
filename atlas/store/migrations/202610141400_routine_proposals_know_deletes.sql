-- A proposal either saves its definition (a new routine or an edit) or deletes the routine it
-- names; an edit keeps what the routine was when proposed, for the card's "was" lines.
ALTER TABLE routine_proposals ADD COLUMN change TEXT NOT NULL DEFAULT 'save'
    CHECK(change IN ('save','delete'));
ALTER TABLE routine_proposals ADD COLUMN previous TEXT;
