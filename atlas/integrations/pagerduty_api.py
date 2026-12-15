"""PagerDuty REST API v2 connector definition with US and EU regional routing."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

PAGERDUTY_APP: App = App(
    id="pagerduty",
    name="PagerDuty",
    what="Incidents, on-call schedules, services and escalation policies",
    shelf="code",
    route=ApiRoute(
        base="https://api.pagerduty.com",
        hosts=("api.pagerduty.com", "api.eu.pagerduty.com"),
        region_bases={
            "us": "https://api.pagerduty.com",
            "eu": "https://api.eu.pagerduty.com",
        },
        auth="pagerduty",
        headers={"Accept": "application/vnd.pagerduty+json;version=2"},
        response_bytes=2 * 1024 * 1024,
        withheld=("api_key", "token"),
    ),
    connects_by="key",
    reads=(
        "your PagerDuty incidents, notes, on-call schedules, services, escalation policies"
        " and log entries"
    ),
    may_change=(
        "Incident acknowledgements, resolutions, snoozes, notes and new incidents you approve"
    ),
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In PagerDuty, open User Settings (or Integrations, then API Access Keys) and create"
            " a REST API token. Paste the token and choose your service region here."
        ),
        link="https://support.pagerduty.com/main/docs/api-access-keys",
    ),
    key_check=KeyCheck("get_current_user", account=("user.id",)),
    settings=(
        AppSetting(
            "region",
            "PagerDuty region",
            "Your PagerDuty service region (US or EU).",
            "choice",
            "with_key",
            default="us",
            choices=(
                ("us", "US (api.pagerduty.com)"),
                ("eu", "EU (api.eu.pagerduty.com)"),
            ),
            identity=True,
        ),
    ),
    free=(
        "get_current_user",
        "list_incidents",
        "get_incident",
        "list_incident_notes",
        "list_oncalls",
        "list_services",
        "list_escalation_policies",
        "list_schedules",
        "list_log_entries",
    ),
    changes=(
        "update_incident",
        "add_incident_note",
        "create_incident",
        "snooze_incident",
    ),
    seen_by_others=("add_incident_note", "create_incident"),
    caps=(
        Cap("list_incidents", "limit", 100),
        Cap("list_services", "limit", 100),
        Cap("list_oncalls", "limit", 100),
    ),
    only_listed=True,
)
