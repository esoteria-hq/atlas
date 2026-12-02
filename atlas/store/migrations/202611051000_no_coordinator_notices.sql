-- A change in the user's apps no longer waits for the Coordinator: the Decision model's wake
-- starts its Wake-up directly (docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md). A
-- change still waiting on a notice is pending and is admitted on the next pass.
DROP INDEX coordinator_notices_waiting;
DROP INDEX coordinator_notices_looked_into;
DROP TABLE coordinator_notices;
