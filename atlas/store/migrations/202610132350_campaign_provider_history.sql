CREATE TABLE campaign_provider_history (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    connection_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    leads_json TEXT NOT NULL,
    sequence_json TEXT NOT NULL,
    PRIMARY KEY(campaign_id,connection_id,external_id,revision)
);
INSERT INTO campaign_provider_history SELECT campaign_id,connection_id,external_id,
    prepared_revision,leads_json,sequence_json FROM campaign_providers;
