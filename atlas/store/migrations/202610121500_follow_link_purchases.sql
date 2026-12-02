-- Following the rep's Link purchases (`finance.buy` cards): every 5 seconds while one waits for the
-- rep's Allow in Link or is being paid, resting otherwise (next_run_at far ahead, 9999-12-31) until a
-- new purchase makes it due. Run by the engine (`atlas serve`), which holds the cloud computer that
-- pays, never by `atlas worker` (docs/adr/2026-10-12-the-engine-runs-the-link-purchases-job.md).
INSERT INTO jobs (id, kind, every_seconds, next_run_at)
VALUES ('link.purchases', 'link.purchases', 5, 253402300799);
