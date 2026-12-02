"""The automation apps of the apps table (`atlas.apps`), on the Connectors page's Automation shelf,
in the order it lists them: n8n, at the rep's own instance."""

from atlas.apps_entry import App, AppSetting, McpRoute

AUTOMATION_APPS: tuple[App, ...] = (
    App(
        id="n8n",
        name="n8n",
        what="Your own workflows, run when you ask",
        shelf="automation",
        # Each instance's MCP server is at /mcp-server/http there and signs clients in at the
        # instance itself, registering them dynamically at /mcp-oauth/register; Atlas asks no
        # scopes (docs.n8n.io/connect/connect-to-n8n-mcp-server, 2026-10-12).
        route=McpRoute("/mcp-server/http"),
        connects_by="address_then_sign_in",
        # An instance's MCP access is off until an admin switches it on, and a workflow shows
        # only once it is made available in MCP.
        reads=(
            "the workflows your n8n admin made available to Atlas, their runs, your projects and"
            " data tables, and your credentials' names (an n8n admin must switch on MCP access,"
            " then make each workflow available in MCP)"
        ),
        may_change="Workflows you ask Atlas to run, build or change",
        # None of its tools says who the rep is: each instance keeps one connection.
        who_signed_in=None,
        settings=(
            AppSetting(
                id="address",
                label="Your n8n address",
                help=(
                    "The address you open n8n at, on n8n's cloud or your company's own, such as"
                    " https://acme.app.n8n.cloud. Atlas signs in there."
                ),
                kind="text",
                asked="before_sign_in",
            ),
        ),
        # n8n's tools (docs.n8n.io/connect/connect-to-n8n-mcp-server/mcp-server-tools-reference,
        # 2026-10-12): those that only read. Running or testing a workflow, and building,
        # changing or publishing one, an agent or a data table, are changes the rep asks for;
        # each run counts as one of the instance's executions.
        free=(
            "search_workflows",
            "get_workflow_details",
            "prepare_workflow_pin_data",
            "get_workflow_history",
            "get_workflow_version",
            "get_workflow_versions_diff",
            "search_projects",
            "search_folders",
            "list_workflow_tags",
            "get_workflow_execution",
            "search_workflow_executions",
            # The credentials' names and types, never their secrets.
            "list_credentials",
            "get_instance_context",
            "get_instance_activity",
            "expand_instance_activity",
            "get_node_usage",
            "get_workflow_sdk_reference",
            "search_nodes",
            "get_node_types",
            "get_workflow_best_practices",
            "explore_node_resources",
            "validate_workflow",
            "validate_node_config",
            "search_agents",
            "get_agent",
            "get_agent_builder_reference",
            "discover_agent_assets",
            "list_agent_versions",
            "validate_agent",
            "search_data_tables",
        ),
        # Archiving a workflow and its deletes; connecting an agent to Slack, Telegram or Linear
        # gives it a credential. Deleting or archiving workflows, executions, users or projects,
        # and creating, changing or deleting credentials, fall to the words of their names
        # (`atlas.tools.app_rules`).
        never=(
            "archive_workflow",
            "delete_agent",
            "delete_data_table_column",
            "update_agent_integration",
        ),
    ),
)
