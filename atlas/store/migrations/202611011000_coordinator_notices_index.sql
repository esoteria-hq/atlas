-- The Coordinator looks for waiting notices, the ones its runs left undecided and the ones it had
-- looked into every pass, and notices are kept for good: each look reads only its own rows.
CREATE INDEX coordinator_notices_waiting ON coordinator_notices(decision, claimed_by);
CREATE INDEX coordinator_notices_looked_into ON coordinator_notices(decision, started);
