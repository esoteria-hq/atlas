-- Atlas withdraws a card of its own whose ask is already done or no longer applies
-- (.scratch/proactive-rounds/issues/04-news-joins-a-card-stale-cards-withdrawn.md): kept with the
-- card's dismissal, so What Atlas did says why it went and still offers Bring back. Null for the
-- rep's own Dismiss.
ALTER TABLE card_dismissals ADD COLUMN withdrawn_reason TEXT;
