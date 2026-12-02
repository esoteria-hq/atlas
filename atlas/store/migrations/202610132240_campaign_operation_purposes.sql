ALTER TABLE campaign_operations ADD COLUMN purpose TEXT NOT NULL DEFAULT 'execution' CHECK(purpose IN ('execution','recordkeeping','control','correction'));
