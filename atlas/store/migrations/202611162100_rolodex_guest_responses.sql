-- Each guest's answer to a meeting's invitation, as the calendar gives it (accepted, tentative,
-- declined, or needsAction for one who never answered; the organizer accepted), so a Rolodex
-- reading is told who never answered (`api.rolodex_batches`). '' for an email's people, and for
-- guests kept before this until the calendar's look reads their meeting again.
ALTER TABLE rolodex_item_people ADD COLUMN response TEXT NOT NULL DEFAULT ''
    CHECK (response IN ('', 'accepted', 'tentative', 'declined', 'needsAction'));
