# Datadog task procedures

## Alert, log, and metric triage

1. Call `SearchAppActions` with `app="datadog"` to confirm exact action schemas.
2. Call `list_monitors` (filtering by `group_states="alert,warn"`, `tags`, or `name`) and `get_monitor` to inspect firing alerts and mute status.
3. Call `search_logs` with bounded `filter.from` and `filter.to`, `sort="-timestamp"`, and `page.limit`, and call `query_metrics` with Unix epoch seconds `from` and `to`.
4. Use `list_dashboards`, `get_dashboard`, `list_slos`, `list_services`, `list_incidents`, and `get_incident` for full service and incident context.

## Approval-gated writes

1. Read the current monitor or incident state before proposing any change.
2. Before running `mute_monitor`, `unmute_monitor`, `create_incident`, or `update_incident`, present the exact target and parameters through Atlas's action review and wait for explicit user approval.
