-- Existing cards stay visible; new occurrences remain quiet until useful delivery.
ALTER TABLE execution_cards ADD COLUMN visible INTEGER NOT NULL DEFAULT 0 CHECK (visible IN (0,1));
UPDATE execution_cards SET visible=1;
ALTER TABLE routines ADD COLUMN delivery TEXT NOT NULL DEFAULT 'deliverable'
 CHECK (delivery IN ('updates','deliverable','reminder'));
UPDATE routines SET delivery='updates' WHERE monitoring_json!='null';
