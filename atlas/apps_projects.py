"""The project and task trackers of the apps table (`atlas.apps`), on the Connectors page's Projects
and tasks shelf, in the order it lists them: each reached through the vendor's own MCP server
(`.scratch/vendor-mcp-apps/spec.md`; each server's live metadata and tools,
`.scratch/vendor-mcp-apps/research/`, 2026-10-15)."""

from atlas.apps_entry import App, McpRoute, WhoSignedIn

PROJECT_APPS: tuple[App, ...] = (
    App(
        id="atlassian",
        name="Atlassian",
        what="Jira issues and Confluence pages",
        shelf="projects",
        # Atlassian's v2 server, which v1 becomes on 2027-03-01. `?tools=all` lists every tool by
        # name: by default it hides most behind `execute*` tools that run any of them, which a
        # sheet refusing by name can't hold. Its scopes are only Jira's and Confluence's reads,
        # writes and searches: its delete, admin and Rovo-credit tools need scopes it isn't
        # asked, and `offline_access` gives the refresh token.
        route=McpRoute(
            "https://mcp.atlassian.com/v2/mcp?tools=all",
            scopes=(
                *("read:me", "read:account", "offline_access"),
                *("read:jira:agent-interface", "write:jira:agent-interface"),
                *("search:jira:agent-interface", "read:confluence:agent-interface"),
                *("write:confluence:agent-interface", "search:confluence:agent-interface"),
            ),
        ),
        connects_by="sign_in",
        reads=(
            "your Jira issues, projects, boards and sprints, and your Confluence pages, spaces and"
            " comments (your Atlassian admin must first allow Atlas's address)"
        ),
        may_change="Issues, comments and pages you ask for",
        # `atlassianUserInfo`'s fields aren't published: one connection until a live answer.
        who_signed_in=None,
        free=(
            *("atlassianUserInfo", "getAccessibleAtlassianResources", "getContentFormatGuide"),
            *("getJiraIssue", "listJiraProjects", "listJiraProjectIssueTypesMetadata"),
            *("getJiraIssueTypeMetaWithFields", "listJiraIssueTransitions"),
            *("listJiraIssueLinkTypes", "listJiraIssueRemoteIssueLinks", "listJiraIssueWorklogs"),
            *("lookupJiraAccountId", "listJiraIssueAssignableUsers", "listJiraIssueComments"),
            *("listJiraIssueChangelogs", "getJiraCurrentUser", "getJiraUser", "listJiraStatuses"),
            *("listJiraProjectComponents", "getJiraProjectVersions"),
            *("getJiraProjectVersionRelatedWork", "listJiraBoards", "getJiraBoardConfig"),
            *("getJiraBoardIssueData", "getJiraBoardSprintData", "listJiraBoardSprints"),
            *("listJiraFilters", "listJiraDashboards", "getJiraEntityProperty"),
            *("downloadJiraIssueAttachment", "searchJiraIssuesUsingJql"),
            *("getConfluenceContent", "listConfluenceContent", "listConfluenceSpaces"),
            *("getConfluenceSpace", "getConfluenceSpaceInstructions"),
            *("getConfluencePersonalSpace", "listConfluenceComments", "getConfluenceComment"),
            *("listConfluenceContentVersions", "getConfluenceContentVersion"),
            *("diffConfluenceContentVersions", "listConfluenceAttachments"),
            *("getConfluenceAttachment", "downloadConfluenceAttachment"),
            *("getConfluenceReactions", "getConfluenceTask", "listConfluenceTasks"),
            *("listConfluenceTemplates", "getConfluenceTemplate"),
            *("resolveConfluenceContentMacros", "searchConfluence"),
        ),
        # The tools that run any other by name, project and space admin, archiving, permissions,
        # public links, and those spending Rovo credits.
        never=(
            *("discover", "executeRead", "executeWrite", "executeDestructive"),
            *("manageJiraProjectVersion", "manageJiraProjectVersionRelatedWork"),
            "manageJiraSprint",
            *("createJiraBoard", "editJiraEntityProperty", "convertJiraIssueHierarchy"),
            *("createJiraProject", "updateJiraProject", "getJiraWorkflows"),
            *("getJiraWorkflowEditorLink", "getJiraScreen", "updateJiraScreen"),
            *("archiveConfluenceContent", "createConfluenceSpace"),
            "setConfluenceSpaceInstructions",
            *("enableConfluencePublicLink", "disableConfluencePublicLink"),
            *("getConfluencePublicLinkStatus", "exportConfluenceContent"),
            *("createConfluenceInfographicForPage", "editConfluenceInfographicForPage"),
            *("createConfluenceMauiApp", "editConfluenceMauiApp", "getConfluenceMauiApp"),
            *("getTeamworkGraphContext", "getTeamworkGraphObject", "getPeopleInfo"),
            *("getWorkPortfolio", "getWorkActivity", "getPullRequests", "getCollaborators"),
            *("createTeam", "updateTeam"),
        ),
        # Its content restriction reads and changes, whatever their names.
        never_words=("restriction",),
    ),
    App(
        id="asana",
        name="Asana",
        what="Tasks, projects and portfolios",
        shelf="projects",
        # Asana's V2 server registers no clients: Atlas signs in as the MCP app Esoteria registers
        # in Asana's developer console, asking no scope (any other is refused).
        route=McpRoute(
            "https://mcp.asana.com/v2/mcp",
            client=("ATLAS_ASANA_CLIENT_ID", "ATLAS_ASANA_CLIENT_SECRET"),
        ),
        connects_by="sign_in",
        reads=(
            "your tasks, projects, portfolios and their status updates in the workspace you pick"
        ),
        may_change="Tasks, comments and status updates you ask for",
        # `get_me`'s fields aren't published: one connection until a live answer.
        who_signed_in=None,
        free=(
            *("search_objects", "get_task", "get_tasks", "get_my_tasks", "search_tasks"),
            *("get_project", "get_projects", "get_portfolio", "get_portfolios"),
            *("get_items_for_portfolio", "get_status_overview", "get_attachments"),
            *("get_user", "get_me", "get_teams", "get_agent", "get_workspace_agents"),
        ),
        # Its delete, everyone in the workspace, and the previews that wait on a widget only
        # Claude and ChatGPT show.
        never=(
            *("delete_task", "get_users"),
            *("create_task_preview", "create_project_preview", "search_tasks_preview"),
        ),
    ),
    App(
        id="monday",
        name="monday.com",
        what="Boards, items and docs",
        shelf="projects",
        # monday names no scopes. Every account's admin approves Atlas once, on the sign-in page.
        route=McpRoute("https://mcp.monday.com/mcp"),
        connects_by="sign_in",
        reads=(
            "your boards, items, updates, docs and forms (your monday.com admin approves Atlas the"
            " first time)"
        ),
        may_change="Items, updates and docs you ask for",
        # Its user reads hold no email Atlas can reach: one connection.
        who_signed_in=None,
        free=(
            *("get_board_info", "get_board_items_page", "get_board_activity", "get_board_schema"),
            *("get_full_board_data", "board_insights", "get_column_type_info", "list_workspaces"),
            *("workspace_info", "read_docs", "get_updates", "list_users_and_teams"),
            *("get_user_context", "search", "get_assets", "fetch_file_content", "get_form"),
            *("all_widgets_schema", "check_template_status", "fetch_custom_activity"),
            *("get_object_schemas", "link_board_items_workflow", "list_automations"),
            "get_automation_runs",
            *("get_automation_statistics", "get_monday_knowledge", "get_notetaker_meetings"),
            *("get_monday_dev_sprints_boards", "get_sprints_metadata"),
        ),
        # Its deletes and undo, workspace and schema admin, automations, agents and workflows,
        # the raw API, notifications and reports to monday, which tools are on, those likely
        # spending monday's AI credits, and the widgets only its own hosts show.
        never=(
            *("delete_item", "delete_column", "delete_update", "delete_object_schema"),
            *("delete_object_schema_columns", "form_questions_editor", "undo_action"),
            *("remove_ai_from_column", "create_workspace", "update_workspace"),
            *("create_object_schema", "update_object_schema", "manage_object_schema_columns"),
            *("manage_object_schema_board_connection", "set_object_schema_column_active_state"),
            *("manage_automations", "create_automation", "manage_agent", "manage_agent_triggers"),
            *("manage_agent_skills", "manage_agent_knowledge", "agent_catalog"),
            *("plan_workflow", "create_workflow", "update_workflow", "publish_workflow"),
            *("all_monday_api", "all_api_write", "all_api_read", "get_graphql_schema"),
            *("get_type_details", "create_notification", "submit_bug_or_feature_request"),
            *("manage_tools", "configure_ai_column", "get_sprint_summary"),
            *("show_table", "show_chart", "show_battery", "show_assign"),
        ),
    ),
    App(
        id="clickup",
        name="ClickUp",
        what="Tasks, lists and docs",
        shelf="projects",
        # ClickUp's metadata grants no refresh: a sign-in lasts as long as its access.
        route=McpRoute("https://mcp.clickup.com/mcp", scopes=("read", "write"), refreshes=False),
        connects_by="sign_in",
        reads=(
            "your tasks, lists, docs, comments and time in the workspaces you pick (each call"
            " counts toward ClickUp's daily limit for your plan)"
        ),
        may_change="Tasks, comments and docs you ask for",
        who_signed_in=None,
        free=(
            *("clickup_get_task", "clickup_search", "clickup_filter_tasks"),
            *("clickup_get_task_comments", "clickup_get_threaded_comments"),
            *("clickup_get_custom_fields", "clickup_list_document_pages"),
            *("clickup_get_document_pages", "clickup_list_document_page_attachments"),
            *("clickup_download_document_page_attachment", "clickup_get_workspace_hierarchy"),
            *("clickup_get_list", "clickup_get_folder", "clickup_download_task_attachment"),
            *("clickup_get_current_time_entry", "clickup_get_time_entries"),
            *("clickup_get_task_time_in_status", "clickup_get_bulk_tasks_time_in_status"),
            *("clickup_get_chat_channels", "clickup_get_chat_channel_messages"),
            *("clickup_get_chat_message_replies", "clickup_search_reminders"),
            *("clickup_get_operators", "clickup_get_schema", "clickup_resolve_assignees"),
        ),
        # Its deletes, its merge (the target absorbs the others), and its operator, which runs
        # whatever operator the workspace enables.
        never=(
            *("clickup_delete_task", "clickup_delete_comment", "clickup_merge_tasks"),
            *("clickup_execute_operator", "clickup_get_workspace_members"),
        ),
    ),
    App(
        id="todoist",
        name="Todoist",
        what="Your to-dos and projects",
        shelf="projects",
        route=McpRoute("https://ai.todoist.net/mcp", scopes=("data:read_write",)),
        connects_by="sign_in",
        reads="your tasks, projects, sections, labels, comments and reminders",
        may_change="Tasks, projects and comments you ask for",
        # `user-info`'s structured answer (Doist/todoist-mcp, 2026-10-15).
        who_signed_in=WhoSignedIn(
            "user-info", account=("userId",), address="email", name=("fullName",)
        ),
        free=(
            *("find-tasks", "find-tasks-by-date", "find-completed-tasks", "find-projects"),
            *("find-sections", "find-labels", "find-filters", "find-comments", "find-reminders"),
            *("view-attachment", "find-activity", "get-productivity-stats", "get-project-health"),
            *("get-project-activity-stats", "get-workspace-insights", "get-overview"),
            *("fetch-object", "user-info", "list-workspaces", "export-project-template"),
            *("search", "fetch", "find-project-collaborators"),
        ),
        # Its delete, archiving a project, and moving one between the rep's own and a team
        # workspace, which changes who sees it.
        never=("delete-object", "project-management", "project-move"),
    ),
    App(
        id="airtable",
        name="Airtable",
        what="Bases, tables and records",
        shelf="projects",
        # Airtable's metadata names its host as the resource, and an issuer with a path.
        route=McpRoute(
            "https://mcp.airtable.com/mcp",
            scopes=(
                *("data.records:read", "data.records:write", "schema.bases:read"),
                *("schema.bases:write", "data.recordComments:read", "data.recordComments:write"),
                "workspacesAndBases:read",
            ),
        ),
        connects_by="sign_in",
        reads="the bases you pick: their tables, records, interfaces and automations",
        may_change="Records, tables and fields you ask for",
        who_signed_in=None,
        free=(
            *("list_bases", "search_bases", "list_workspaces", "list_tables_for_base"),
            *("get_table_schema", "list_views_for_table", "list_records_for_table"),
            *("search_records", "search_candidate_linked_records", "list_pages_for_base"),
            *("list_records_for_page", "get_record_for_page", "describe_page_element"),
            *("describe_page_type", "get_form_schema", "list_automations", "get_automation"),
            "get_create_automation_instructions",
        ),
        # Its deletes and undo, the rep's other connected accounts, a widget only its own hosts
        # show, and what sets off the base's own automations.
        never=(
            *("delete_records_for_table", "delete_table", "delete_interface", "delete_page"),
            *("delete_automation", "list_external_accounts", "fetch_automation_input_data"),
            *("display_records_for_table", "submit_form", "test_automation_webhook_trigger"),
            "revert_action",
        ),
    ),
)
