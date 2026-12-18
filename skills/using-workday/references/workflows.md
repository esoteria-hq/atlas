# Workday task procedures

## Read-only HR, time-off, org, and recruiting queries

1. Call `SearchAppActions` with `app="workday"` to confirm exact action schemas.
2. Call `get_current_worker`, `list_workers`, and `get_worker` to look up worker records.
3. Call `list_time_off_entries`, `list_organizations`, and `list_job_requisitions` with explicit `limit` and date or search filters to keep responses focused.
