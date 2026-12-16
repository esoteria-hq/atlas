"""Dev/Ops and support connectors: Datadog, PagerDuty, AWS, and Intercom REST."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

AWS_REGIONS: tuple[tuple[str, str], ...] = (
    ("us-east-1", "US East (N. Virginia) · us-east-1"),
    ("us-east-2", "US East (Ohio) · us-east-2"),
    ("us-west-1", "US West (N. California) · us-west-1"),
    ("us-west-2", "US West (Oregon) · us-west-2"),
    ("eu-west-1", "EU (Ireland) · eu-west-1"),
    ("eu-west-2", "EU (London) · eu-west-2"),
    ("eu-central-1", "EU (Frankfurt) · eu-central-1"),
    ("ap-southeast-1", "Asia Pacific (Singapore) · ap-southeast-1"),
    ("ap-southeast-2", "Asia Pacific (Sydney) · ap-southeast-2"),
    ("ap-northeast-1", "Asia Pacific (Tokyo) · ap-northeast-1"),
)

_DATADOG_REGION_BASES: dict[str, str] = {
    "us1": "https://api.datadoghq.com",
    "us3": "https://api.us3.datadoghq.com",
    "us5": "https://api.us5.datadoghq.com",
    "eu1": "https://api.datadoghq.eu",
    "ap1": "https://api.ap1.datadoghq.com",
}

DATADOG_APP: App = App(
    id="datadog",
    name="Datadog",
    what="Monitors, logs, metrics, dashboards, SLOs, and incidents",
    shelf="code",
    route=ApiRoute(
        base="https://api.datadoghq.com",
        hosts=(
            "api.datadoghq.com",
            "api.us3.datadoghq.com",
            "api.us5.datadoghq.com",
            "api.datadoghq.eu",
            "api.ap1.datadoghq.com",
        ),
        region_bases=_DATADOG_REGION_BASES,
        auth="dd_api_key",
        bound_secret_headers={"DD-APPLICATION-KEY": "application_key"},
        response_bytes=2 * 1024 * 1024,
        withheld=("api_key", "application_key", "key"),
    ),
    connects_by="key",
    reads="your Datadog monitors, logs, metrics, dashboards, incidents, SLOs, and service catalog",
    may_change="Monitor mutes and Datadog incidents you ask Atlas to change, only on your yes",
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In Datadog, open Organization Settings, then API Keys, and copy an API key. "
            "Create an Application Key in Organization Settings -> Application Keys with read "
            "scopes for monitors, logs, metrics, and incidents, and choose your Datadog site."
        ),
        link="https://docs.datadoghq.com/account_management/api-app-keys/",
    ),
    settings=(
        AppSetting(
            "region",
            "Datadog site",
            "Your Datadog site region (US1, US3, US5, EU1, or AP1).",
            "choice",
            "with_key",
            default="us1",
            choices=(
                ("us1", "US1 (datadoghq.com)"),
                ("us3", "US3 (us3.datadoghq.com)"),
                ("us5", "US5 (us5.datadoghq.com)"),
                ("eu1", "EU1 (datadoghq.eu)"),
                ("ap1", "AP1 (ap1.datadoghq.com)"),
            ),
            identity=True,
        ),
        AppSetting(
            "application_key",
            "Application Key",
            "Create an Application Key in Organization Settings -> Application Keys with read "
            "scopes for monitors, logs, metrics, and incidents.",
            "text",
            "with_key",
            secret=True,
        ),
    ),
    key_check=KeyCheck("validate_keys"),
    free=(
        "validate_keys",
        "list_monitors",
        "get_monitor",
        "search_logs",
        "query_metrics",
        "list_dashboards",
        "get_dashboard",
        "list_incidents",
        "get_incident",
        "list_slos",
        "list_services",
    ),
    changes=(
        "mute_monitor",
        "unmute_monitor",
        "create_incident",
        "update_incident",
    ),
    caps=(
        Cap("list_monitors", "page_size", 100),
        Cap("list_slos", "limit", 100),
    ),
    only_listed=True,
)

PAGERDUTY_APP: App = App(
    id="pagerduty",
    name="PagerDuty",
    what="Incidents, on-call schedules, services and escalations",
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

AWS_APP: App = App(
    id="aws",
    name="AWS",
    what="Read-only AWS costs, CloudWatch, EC2, ECS, Lambda and S3",
    shelf="code",
    route=ApiRoute(
        base="https://sts.amazonaws.com",
        hosts=("sts.amazonaws.com",),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=("SecretAccessKey", "SessionToken", "aws_secret_access_key", "aws_session_token"),
    ),
    connects_by="key",
    reads=(
        "your AWS account identity, S3 buckets, EC2, ECS, Lambda, RDS resources,"
        " CloudWatch logs and metrics, and Cost Explorer spend"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        "Create a read-only IAM user or STS credential (ReadOnlyAccess or scoped"
        " Cost/CloudWatch/EC2/Lambda/RDS/S3 read policy) and paste its Secret Access Key here.",
        "https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_access-keys.html",
    ),
    key_check=KeyCheck("get_caller_identity", account=("account",)),
    settings=(
        AppSetting(
            "access_key_id",
            "Access Key ID",
            "Your IAM Access Key ID (for example AKIA... or ASIA...).",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "region",
            "Default AWS region",
            "The default AWS region for EC2, ECS, Lambda, RDS, and CloudWatch reads.",
            "choice",
            "with_key",
            default="us-east-1",
            choices=AWS_REGIONS,
        ),
        AppSetting(
            "session_token",
            "Session Token (optional)",
            "Only needed for temporary STS credentials (ASIA...). Leave blank for IAM user keys.",
            "text",
            "with_key",
            default="",
            secret=True,
        ),
    ),
    free=(
        "get_caller_identity",
        "list_s3_buckets",
        "describe_ec2_instances",
        "list_ecs_clusters",
        "list_lambda_functions",
        "describe_rds_instances",
        "describe_log_groups",
        "filter_log_events",
        "get_metric_statistics",
        "get_cost_and_usage",
    ),
    only_listed=True,
)

INTERCOM_APP: App = App(
    id="intercom",
    name="Intercom",
    what="Your customers' conversations and help articles",
    shelf="crm",
    route=ApiRoute(
        base="https://api.intercom.io",
        hosts=("api.intercom.io", "api.eu.intercom.io", "api.au.intercom.io"),
        auth="bearer",
        headers={"Intercom-Version": "2.11", "Accept": "application/json"},
        withheld=("access_token", "token"),
        region_bases={
            "us": "https://api.intercom.io",
            "eu": "https://api.eu.intercom.io",
            "au": "https://api.au.intercom.io",
        },
        response_bytes=2 * 1024 * 1024,
    ),
    connects_by="key",
    reads="your customers' conversations, contacts, companies, admins and help articles",
    may_change="Conversation replies, contact notes and help articles you approve",
    who_signed_in=None,
    key_help=KeyHelp(
        "In the Intercom Developer Hub, open your workspace app, go to Authentication,"
        " and copy the Access Token.",
        "https://developers.intercom.com/docs/build-an-integration/learn-more/authentication/",
    ),
    key_check=KeyCheck("get_me", account=("app.id_code", "id")),
    settings=(
        AppSetting(
            "region",
            "Intercom region",
            "Your Intercom workspace data hosting region (US, EU, or AU).",
            "choice",
            "with_key",
            default="us",
            choices=(
                ("us", "US (api.intercom.io)"),
                ("eu", "EU (api.eu.intercom.io)"),
                ("au", "AU (api.au.intercom.io)"),
            ),
            identity=True,
        ),
    ),
    switched_off=None,
    free=(
        "get_me",
        "list_conversations",
        "get_conversation",
        "search_conversations",
        "search_contacts",
        "get_contact",
        "list_companies",
        "list_articles",
        "get_article",
        "list_admins",
    ),
    changes=("reply_conversation", "create_note", "create_article"),
    seen_by_others=("reply_conversation", "create_article"),
    caps=(
        Cap("list_conversations", "per_page", 50),
        Cap("list_companies", "per_page", 50),
        Cap("list_articles", "per_page", 50),
    ),
    only_listed=True,
)

DEVOPS_CONNECTOR_APPS: tuple[App, ...] = (
    DATADOG_APP,
    PAGERDUTY_APP,
    AWS_APP,
)
