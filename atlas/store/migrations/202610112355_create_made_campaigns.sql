-- Campaigns Atlas made in the rep's Instantly workspaces, by the connection they were made
-- through. Atlas changes only these: editing and pausing one, and adding people to it while it
-- isn't sending. Removing the connection forgets them. Times are Unix seconds (REAL).

CREATE TABLE made_campaigns (
    connection_id TEXT NOT NULL REFERENCES connections (id) ON DELETE CASCADE,
    campaign_id TEXT NOT NULL,
    name TEXT NOT NULL,
    -- The prospect list it was made for; NULL once that list is gone.
    list_id TEXT REFERENCES prospect_lists (id) ON DELETE SET NULL,
    made_at REAL NOT NULL,
    PRIMARY KEY (connection_id, campaign_id)
);
