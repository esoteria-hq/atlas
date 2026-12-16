"""Read-only Data Warehouse connectors: Google BigQuery and Snowflake."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

BIGQUERY_DEFAULT_MAX_BYTES_BILLED: int = 1 * 1024 * 1024 * 1024  # 1 GiB
BIGQUERY_MAX_BYTES_BILLED_LIMIT: int = 10 * 1024 * 1024 * 1024  # 10 GiB

BIGQUERY_APP: App = App(
    id="bigquery",
    name="BigQuery",
    what="Read-only BigQuery datasets, tables, jobs and SQL",
    shelf="code",
    route=ApiRoute(
        base="https://bigquery.googleapis.com",
        hosts=("bigquery.googleapis.com",),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=(
            "private_key",
            "private_key_id",
            "access_token",
            "client_secret",
            "refresh_token",
            "token",
        ),
    ),
    connects_by="key",
    reads=(
        "your BigQuery datasets, table schemas, sample rows, job metadata, and read-only SQL"
        " query results"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "Paste either a Google Cloud OAuth access token or a read-only Google Cloud Service"
            " Account JSON key (BigQuery Data Viewer and BigQuery Job User), then enter your GCP"
            " project ID."
        ),
        link="https://cloud.google.com/bigquery/docs/authentication",
    ),
    key_check=KeyCheck("list_datasets"),
    settings=(
        AppSetting(
            "project_id",
            "GCP Project ID",
            "Your Google Cloud project ID (6-30 lowercase letters, digits, or hyphens).",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "location",
            "Default location (optional)",
            "Optional BigQuery processing location such as US, EU, or us-central1.",
            "text",
            "with_key",
            default="",
        ),
        AppSetting(
            "max_bytes_billed",
            "Max bytes billed (optional)",
            "Per-query scan cap in bytes (default 1073741824 = 1 GiB, maximum 10737418240 ="
            " 10 GiB).",
            "number",
            "with_key",
            default=str(BIGQUERY_DEFAULT_MAX_BYTES_BILLED),
        ),
    ),
    free=(
        "list_datasets",
        "get_dataset",
        "list_tables",
        "get_table",
        "list_table_data",
        "query_readonly",
        "list_jobs",
        "get_job",
    ),
    changes=(),
    caps=(
        Cap("list_datasets", "max_results", 100),
        Cap("list_tables", "max_results", 100),
        Cap("list_table_data", "max_results", 1000),
        Cap("query_readonly", "max_results", 1000),
        Cap("list_jobs", "max_results", 100),
    ),
    only_listed=True,
)

SNOWFLAKE_APP: App = App(
    id="snowflake",
    name="Snowflake",
    what="Read-only Snowflake schemas, tables, warehouses and SQL",
    shelf="code",
    route=ApiRoute(
        base="https://snowflakecomputing.com",
        hosts=("snowflakecomputing.com",),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=(
            "token",
            "access_token",
            "password",
            "private_key",
            "secret",
        ),
    ),
    connects_by="key",
    reads=(
        "your Snowflake databases, schemas, table definitions, warehouses, and read-only SQL"
        " query results"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In Snowflake, generate a Programmatic Access Token (PAT) or OAuth Bearer token for"
            " a read-only role, and enter your Snowflake account identifier (for example"
            " orgname-account_name or xy12345.us-east-1)."
        ),
        link="https://docs.snowflake.com/en/user-guide/programmatic-access-tokens",
    ),
    key_check=KeyCheck("check_connection"),
    settings=(
        AppSetting(
            "account",
            "Account identifier",
            "Your Snowflake account identifier without https:// or .snowflakecomputing.com"
            " (for example orgname-account_name or xy12345.us-east-1).",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "warehouse",
            "Default warehouse (optional)",
            "Optional Snowflake virtual warehouse used to run read-only queries.",
            "text",
            "with_key",
            default="",
        ),
        AppSetting(
            "database",
            "Default database (optional)",
            "Optional default Snowflake database for queries and metadata inspection.",
            "text",
            "with_key",
            default="",
        ),
        AppSetting(
            "schema",
            "Default schema (optional)",
            "Optional default Snowflake schema for queries and table inspection.",
            "text",
            "with_key",
            default="",
        ),
        AppSetting(
            "role",
            "Role (optional)",
            "Optional read-only Snowflake role for SQL API requests.",
            "text",
            "with_key",
            default="",
        ),
    ),
    free=(
        "check_connection",
        "list_databases",
        "list_schemas",
        "list_tables",
        "describe_table",
        "list_warehouses",
        "query_readonly",
    ),
    changes=(),
    caps=(Cap("query_readonly", "max_rows", 1000),),
    only_listed=True,
)

DATA_CONNECTOR_APPS: tuple[App, ...] = (
    BIGQUERY_APP,
    SNOWFLAKE_APP,
)
