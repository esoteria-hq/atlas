-- Each paid research charge (Tavily's searches and page reads) names the run it was made in, so
-- `atlas cost` counts it toward that run and `atlas trace show` says what the run's research cost.
-- Charges kept before this have none; their task (call_allowances.task_id) still places them.
ALTER TABLE research_charges ADD COLUMN run_id TEXT;
CREATE INDEX research_charges_by_run ON research_charges(run_id);
