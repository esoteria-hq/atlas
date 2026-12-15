---
name: using-datadog
description: "When the user wants to inspect Datadog monitors, search logs, query metrics, review dashboards, SLOs, service catalog entries, or triage incidents, read this before your first Datadog step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Datadog

Use `SearchAppActions` with `app="datadog"` for exact action schemas and `RunAppAction` against the user's connected Datadog site. Never ask for a Datadog API key or Application Key in chat.

## Datadog site regions

Atlas routes every request to the site chosen at connect time:

- `us1`: `api.datadoghq.com`
- `us3`: `api.us3.datadoghq.com`
- `us5`: `api.us5.datadoghq.com`
- `eu1`: `api.datadoghq.eu`
- `ap1`: `api.ap1.datadoghq.com`

## Common workflows

1. **Alert and monitor triage:**
   - Call `list_monitors` with `group_states="alert,warn"` and optional `tags` or `name` to find firing alerts.
   - Call `get_monitor` with `monitor_id` (and `group_states="all"`) to inspect thresholds, mute status, and affected groups.
2. **Log investigation:**
   - Call `search_logs` with `filter` (`query`, `from`, `to` such as `now-15m` to `now`), `sort="-timestamp"`, and `page.limit`.
3. **Metric inspection:**
   - Call `query_metrics` with Unix epoch seconds `from` and `to` and a Datadog metric query such as `avg:system.cpu.user{service:api}`.
4. **Dashboards, SLOs, and Service Catalog:**
   - Use `list_dashboards` and `get_dashboard` to inspect existing dashboards and widget queries.
   - Use `list_slos` to check SLO status and targets, and `list_services` to look up service owners and documentation links.
5. **Incident triage:**
   - Call `list_incidents` (with `page.size` and `page.offset`) and `get_incident` to inspect active or recent incidents.

## Boundaries

- Reads (`validate_keys`, `list_monitors`, `get_monitor`, `search_logs`, `query_metrics`, `list_dashboards`, `get_dashboard`, `list_incidents`, `get_incident`, `list_slos`, `list_services`) run immediately without approval.
- Writes (`mute_monitor`, `unmute_monitor`, `create_incident`, `update_incident`) change Datadog state and require explicit user approval before running.
- Never attempt destructive deletes or API/Application Key management actions.
