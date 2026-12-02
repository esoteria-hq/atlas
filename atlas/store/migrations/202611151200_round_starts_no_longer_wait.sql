-- A Round's start no longer waits before admission for a run on its thread: it is admitted at once
-- and waits at task pickup (docs/adr/2026-11-15-one-run-per-open-item.md). Only the retired
-- `ThreadWaits` tried the starts still waiting, so each is let go, saying why, which the next
-- Round reads and may start again. The stage and the five columns the release before reads move
-- together, as `observations` writes them.
UPDATE proactive_observations
SET stage = 'cancelled',
    admitted = 1,
    closed_reason = 'it waited for another run on its record, and Atlas no longer starts a '
        || 'waiting start; a later round can start it again',
    waiting_reason = NULL,
    waiting_since = NULL
WHERE source = 'atlas.round' AND stage IN ('pending', 'waiting', 'held');
