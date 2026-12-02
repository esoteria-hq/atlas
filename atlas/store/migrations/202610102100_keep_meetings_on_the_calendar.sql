-- Meetings read from calendars. A meeting on the calendar is never proof it was held: its touch
-- is held only with proof, kept here (old Atlas's last word, its ADR-2046): the CRM marking it
-- completed (its link), the rep saying so, or a later email's words (the quote and that email's
-- touch). Beside it, the rep's own answer to the invite: a meeting the rep declined meets no one.
-- The attendees' answers are in touch_people.response.

ALTER TABLE touches ADD COLUMN rep_response TEXT
    CHECK (rep_response IN ('accepted', 'tentative', 'declined', 'needs_action'));

ALTER TABLE touches ADD COLUMN held_by TEXT CHECK (held_by IN ('crm', 'rep', 'quote'));

ALTER TABLE touches ADD COLUMN held_quote TEXT;

ALTER TABLE touches ADD COLUMN held_quoted_in TEXT REFERENCES touches (id);

ALTER TABLE touches ADD COLUMN held_crm_link_id INTEGER REFERENCES crm_links (id);
