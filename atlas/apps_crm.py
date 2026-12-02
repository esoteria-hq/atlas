"""The CRMs of the apps table (`atlas.apps`), on the Connectors page's CRM shelf, in the order it
lists them."""

from atlas.apps_entry import (
    ApiRoute,
    App,
    AppSetting,
    EsoteriasApp,
    KeyCheck,
    KeyHelp,
    LaunchAction,
    McpRoute,
    WhoSignedIn,
)

CRM_APPS: tuple[App, ...] = (
    App(
        id="attio",
        name="Attio",
        what="Records, notes and lists",
        shelf="crm",
        # Attio's metadata names app.attio.com as its sign-in server and these scopes (2026-10-12);
        # Atlas asks all three, as the MCP SDKs do.
        route=McpRoute("https://mcp.attio.com/mcp", scopes=("mcp", "offline_access", "openid")),
        connects_by="sign_in",
        reads=(
            "your people, companies, deals and lists, their notes and tasks, and the emails,"
            " meetings and calls on them"
        ),
        may_change="Changes to your records, lists, notes and tasks you ask for",
        # Attio's `whoami` answers in TOON, not JSON, and its fields aren't published, so Atlas
        # reads no account from it: Attio keeps one connection.
        who_signed_in=None,
        # Attio's 42 tools (docs.attio.com/mcp/overview, 2026-10-12): those that only read. Its
        # answers are TOON, passed on as the text they are.
        free=(
            "list-objects",
            "search-records",
            "list-records",
            "get-records-by-ids",
            "list-attribute-definitions",
            "list-lists",
            "list-list-attribute-definitions",
            "list-records-in-list",
            "list-comments",
            "list-comment-replies",
            "search-notes-by-metadata",
            "semantic-search-notes",
            "get-note-body",
            "list-tasks",
            "search-meetings",
            "search-call-recordings-by-metadata",
            "semantic-search-call-recordings",
            "get-call-recording",
            "search-emails-by-metadata",
            "semantic-search-emails",
            "get-email-content",
            "whoami",
            "run-basic-report",
            "query-particle-sql",
        ),
        # Its merge and deletes; `update-list` also changes who may see a list (old Atlas left it
        # out too); who is in the workspace and its teams is the rep's admin's.
        never=(
            "merge-records",
            "delete-comment",
            "delete-task",
            "update-list",
            "list-workspace-members",
            "list-workspace-teams",
        ),
    ),
    App(
        id="close",
        name="Close",
        what="Leads and deals, with their activity",
        shelf="crm",
        # Close's metadata names api.close.com as its sign-in server (2026-10-12). Its updates
        # exist only at its destructive level, which includes the other two; deletes are refused
        # by the sheet.
        route=McpRoute(
            "https://mcp.close.com/mcp", scopes=("mcp.write_destructive", "offline_access")
        ),
        connects_by="sign_in",
        reads="your leads, contacts, opportunities, tasks, notes and their activity",
        may_change="Changes to your leads, contacts, opportunities, tasks and notes you ask for",
        # Close's `org_info` says who the rep is, but how its answer is laid out isn't published:
        # Close keeps one connection.
        who_signed_in=None,
        # Close's read-only tools (developer.close.com/mcp/tools, 2026-10-12), but those of
        # billing, members and roles, and the proposing of a voice agent's change.
        free=(
            "activity_search",
            "aggregation",
            "close_product_knowledge_search",
            "customized_builtin_labels",
            "fetch",
            "fetch_call",
            "fetch_call_task",
            "fetch_comment",
            "fetch_contact",
            "fetch_custom_activity_instance",
            "fetch_custom_object_instance",
            "fetch_custom_object_type",
            "fetch_email",
            "fetch_email_template",
            "fetch_email_thread",
            "fetch_lead",
            "fetch_lead_smart_view",
            "fetch_lead_status",
            "fetch_meeting_transcript",
            "fetch_note",
            "fetch_opportunity",
            "fetch_opportunity_status",
            "fetch_pipeline_and_opportunity_statuses",
            "fetch_sms",
            "fetch_sms_template",
            "fetch_task",
            "fetch_workflow",
            "find_agent_configs",
            "find_call_outcomes",
            "find_call_tasks",
            "find_contact_custom_fields",
            "find_custom_activities",
            "find_custom_activity_instances",
            "find_custom_object_instances",
            "find_custom_object_types",
            "find_email_templates",
            "find_forms",
            "find_lead_custom_fields",
            "find_lead_smart_views",
            "find_lead_statuses",
            "find_meeting_outcomes",
            "find_notes",
            "find_opportunities",
            "find_opportunity_custom_fields",
            "find_pipelines_and_opportunity_statuses",
            "find_scheduling_links",
            "find_sms_templates",
            "find_tasks",
            "find_voice_agents",
            "find_workflows",
            "get_fields",
            "get_voice_agent_overview_report",
            "get_voice_agent_performance_report",
            "get_voice_agents",
            "lead_search",
            "org_info",
            "paginate_search",
            "render_email_template",
            "search",
        ),
        never=(
            # Its deletes.
            "delete_address",
            "delete_call_task",
            "delete_contact",
            "delete_custom_activity_instance",
            "delete_custom_object_instance",
            "delete_email_template",
            "delete_lead",
            "delete_lead_smart_view",
            "delete_lead_status",
            "delete_note",
            "delete_opportunity",
            "delete_opportunity_status_tool",
            "delete_pipeline",
            "delete_sms_template",
            "delete_task",
            # Its members, groups of users, roles and billing.
            "org_users",
            "find_memberships",
            "fetch_membership",
            "list_membership_requests",
            "find_groups",
            "list_roles",
            "fetch_role",
            "get_billing_summary",
            "get_ai_credit_usage",
            "find_invoices",
            "fetch_invoice",
            # As old Atlas left out: calls and its voice agent (which phones people), workflows
            # (Close's sequences, which email people) and email drafts (Atlas drafts its own way).
            "schedule_voice_agent_call",
            "propose_voice_agent_update",
            "apply_voice_agent_update",
            "create_call_task",
            "update_call_task",
            "create_workflow",
            "create_draft_email",
            "update_draft_email",
        ),
    ),
    App(
        id="folk",
        name="folk",
        what="People, companies and deals",
        shelf="crm",
        # folk's metadata names Stytch's server at api.stytch.folk.app and no scopes
        # (2026-10-12); a refresh token comes only with `offline_access`.
        route=McpRoute("https://mcp.folk.app/mcp", scopes=("openid", "offline_access")),
        connects_by="sign_in",
        reads="your people, companies, deals, notes, tasks and interactions",
        may_change="Changes to your people, companies, deals, notes and tasks you ask for",
        # folk's `folk_get_current_user` answers the workspace user's id, email and fullName
        # (developer.folk.app/mcp/tools, 2026-10-12).
        who_signed_in=WhoSignedIn(
            "folk_get_current_user", account=("id",), address="email", name=("fullName",)
        ),
        # folk's 37 tools (developer.folk.app/mcp/tools, 2026-10-12): those that only read.
        free=(
            "folk_get_current_user",
            "folk_get_workspace_structure",
            "folk_search_companies",
            "folk_get_company",
            "folk_search_people",
            "folk_get_person",
            "folk_search_objects",
            "folk_get_object",
            "folk_search_notes",
            "folk_list_groups",
            "folk_list_group_custom_fields",
            "folk_get_group_custom_field",
            "folk_list_interactions",
            "folk_get_interaction",
            "folk_search_tasks",
            "folk_get_task",
        ),
        # folk deletes nothing through its server; who is in a group, their role there and who
        # may see it (a change of visibility resets its members) are the rep's to change.
        never=(
            "folk_list_group_members",
            "folk_add_group_member",
            "folk_update_group_member_role",
            "folk_remove_group_member",
            "folk_update_group",
        ),
    ),
    App(
        id="streak",
        name="Streak",
        what="Pipelines in Gmail",
        shelf="crm",
        # Streak's metadata names its MCP address as its own sign-in server and no scopes
        # (2026-10-12).
        route=McpRoute("https://api.streak.com/mcp"),
        connects_by="sign_in",
        # Streak's MCP server works on its Pro, Pro+ and Enterprise plans
        # (support.streak.com/en/articles/13931874, 2026-10-12).
        reads=(
            "your pipelines, boxes, contacts, organizations and their timelines (needs a Streak"
            " Pro plan or above)"
        ),
        may_change="Changes to your boxes, stages, fields, contacts and comments you ask for",
        # Streak publishes no tool list, so none known says who signed in: Streak keeps one
        # connection.
        who_signed_in=None,
        # The one read old Atlas reviewed; Streak's feedback reaches Streak's people.
        free=("filter_boxes",),
        never=("feedback",),
    ),
    App(
        id="dayai",
        name="Day.ai",
        what="People and deals, with their meetings",
        shelf="crm",
        # Day.ai's metadata names day.ai as its sign-in server and its one scope (2026-10-12). Its
        # registration gives a secret its token endpoint asks for, as its SDK's sign-in shows.
        route=McpRoute("https://day.ai/api/mcp", scopes=("assistant:*:use",)),
        connects_by="sign_in",
        reads=(
            "your people, companies, opportunities and pipelines, meetings and their recordings,"
            " pages, emails and campaigns"
        ),
        may_change=(
            "Changes to your records, tasks, pages and lists you ask for, emails you ask Atlas to"
            " send, and campaigns, which start drafting only on your yes"
        ),
        # Day.ai's `whoami` says who the rep is, but its answer's fields aren't published: Day.ai
        # keeps one connection (each sign-in is for the workspace and assistant the rep picks).
        who_signed_in=None,
        switched_off=(
            "Day.ai's Acceptable Use Policy, (l): automated access needs Day.ai's prior written"
            " consent (old Atlas's terms review, 2026-09-29)."
        ),
        # Day.ai's 78 tools on its Professional plan (github.com/day-ai/day-ai-sdk TOOLS.md,
        # 2026-10-07): those that only read (not its widgets, which it calls read-only but which
        # add to a dashboard), and old Atlas's reviewed read of other plans. Its campaign members
        # are the people a campaign writes to, not the workspace's.
        free=(
            *("search_objects", "read_crm_schema", "read_object_history", "read_property_history"),
            *("resolve_dates", "whoami", "get_share_url", "get_meeting_recording_context"),
            *("get_context_for_meeting_recording_citations", "read_meeting_comments", "read_page"),
            *("read_page_comments", "list_campaigns", "get_campaign_details"),
            *("get_campaign_members_due_to_draft", "get_campaign_drafts_in_flight"),
            *("get_campaign_draft_reasoning", "get_campaign_import_result", "read_folder"),
            *("read_file", "read_csv_file", "analyze_csv", "validate_import_file"),
            *("get_import_progress", "get_import_errors", "get_import_members"),
            *("get_imports_by_object_type", "analyze_pipeline_metrics"),
        ),
        # A campaign member's status and notes; and, on the plans that have them, sending an
        # email or notifying the rep, each run when the rep asks, as any change the rep asks for
        # is (docs/adr/2026-10-10-the-reps-request-authorizes-execution.md).
        changes=("update_campaign_member", "send_email", "send_notification"),
        # Starting a campaign's drafting for all its members (its "launch" mode, the default),
        # whose drafts its people then get.
        launches=(LaunchAction("draft_campaign_outreach", campaign="campaignId"),),
        never=(
            # Who is in the workspace, its AI instruction, and Day.ai's own assistant: its
            # settings and skills, as old Atlas left them out.
            *("manage_workspace_members", "manage_workspace_instructions", "assistant_settings"),
            *("manage_skills", "activate_skill", "deactivate_skill"),
            # Its email sharing rules and Slack connection are the rep's settings; email drafts
            # Atlas writes its own way (old Atlas left all three out).
            *("open_email_sharing_rules", "connect_slack", "create_email_draft"),
            # A folder's tool deletes folders too, a campaign's statuses' removes them, and taking
            # a person out of a campaign is the rep's.
            *("create_or_update_folder", "manage_campaign_member_statuses"),
            "remove_campaign_member",
        ),
    ),
    App(
        id="affinity",
        name="Affinity",
        what="People, companies, deals and who knows whom",
        shelf="crm",
        # Affinity's metadata names login.affinity.co as its sign-in server, which registers no
        # clients but reads Esoteria's client description, and these scopes, which its server's
        # challenge asks for together (2026-10-12).
        route=McpRoute("https://mcp.affinity.co/mcp", scopes=("mcp", "mcp.read", "offline_access")),
        connects_by="sign_in",
        # Affinity's MCP server works on its Scale, Advanced and Enterprise plans.
        reads=(
            "your people, companies, opportunities and lists, their notes, files, meetings and"
            " reminders, and who on your team knows whom (needs an Affinity Scale plan or above)"
        ),
        may_change=(
            "Changes to your people, companies, opportunities, lists, notes and reminders you ask"
            " for"
        ),
        # Affinity's `get_current_user` says who the rep is, but how its answer is laid out isn't
        # published: Affinity keeps one connection.
        who_signed_in=None,
        switched_off=(
            "Affinity's Developer Agreement allows only the uses Affinity approves (2.1.1), no"
            " training AI on its data (3.4) and no sharing keys (3.9) (Esoteria's terms review,"
            " 2026-10-11)."
        ),
        # Affinity's tools (developer.affinity.co/pages/mcp/available-tools, 2026-10-12): those
        # that only read.
        free=(
            "get_current_user",
            "search_persons",
            "get_person_info",
            "get_persons_info",
            "get_person_list_entries",
            "search_companies_top_matches",
            "search_all_companies",
            "get_company_info",
            "get_company_list_entries",
            "render_market_map",
            "get_merge_task",
            "search_opportunities",
            "query_notes",
            "search_notes",
            "get_notes_for_entity",
            "get_entities_attached_to_note",
            "search_files",
            "get_entity_files",
            "get_entity_file_metadata",
            "download_entity_file",
            "get_lists",
            "get_list_info",
            "search_list_entries",
            "get_single_list_entry",
            "get_saved_views",
            "get_saved_view_list_entries",
            "get_entity_fields",
            "get_list_fields",
            "get_list_field_dropdown_options",
            "get_entity_field_dropdown_options",
            "get_field_value_changes",
            "get_meetings",
            "get_meetings_for_entity",
            "get_person_relationships",
            "get_company_relationships",
            "get_coworker_connections",
            "get_investor_executive_connections",
            "render_warm_intro_graph",
            "get_reminders",
            "get_transcript_fragments",
        ),
        # Its seven deletes and its merges; who is on the rep's team is their admin's; its
        # feedback reaches Affinity's people.
        never=(
            "delete_person",
            "delete_company",
            "delete_opportunity",
            "delete_note",
            "delete_list_entries",
            "delete_reminder",
            "delete_list_field_dropdown_option",
            "merge_persons",
            "merge_companies",
            "get_users",
            "send_feedback",
        ),
    ),
    App(
        id="activecampaign",
        name="ActiveCampaign",
        what="Contacts, deals and campaigns",
        shelf="crm",
        # Each account's MCP server is at its own address, which the rep copies whole from its
        # Settings, Developer page (https://<account>.activehosted.com/api/agents/mcp/http,
        # github.com/ActiveCampaign/activecampaign-plugin, 2026-10-12); the rep logs in to their
        # account and approves Atlas there. Its sign-in server's metadata isn't published.
        route=McpRoute(""),
        connects_by="address_then_sign_in",
        reads=(
            "your contacts, their tags, lists and custom fields, your deals and pipelines, and your"
            " campaigns and automations"
        ),
        may_change=(
            "Changes to your contacts, lists, tags and deals you ask for, and automations and"
            " campaigns that reach your contacts only on your yes"
        ),
        # None of its tools says who the rep is: each account keeps one connection.
        who_signed_in=None,
        settings=(
            AppSetting(
                id="address",
                label="Your ActiveCampaign MCP server address",
                help=(
                    "In ActiveCampaign, open Settings, then Developer, and copy your MCP server"
                    " address. It looks like https://acme.activehosted.com/api/agents/mcp/http."
                ),
                kind="text",
                asked="before_sign_in",
            ),
        ),
        switched_off=(
            "ActiveCampaign's Terms of Service, 5.1: a third-party app may reach an account only"
            " with ActiveCampaign's prior written consent (old Atlas's terms review, 2026-09-29)."
        ),
        # ActiveCampaign's 50 tools (developers.activecampaign.com/page/mcp-available-tools,
        # 2026-10-12): those that only read. It deletes nothing.
        free=(
            "list_contacts",
            "get_contact",
            "list_tags",
            "get_tag",
            "list_lists",
            "get_list",
            "list_contact_custom_fields",
            "get_contact_custom_field",
            "list_contact_field_values",
            "get_contact_field_value",
            "list_campaigns",
            "get_campaign",
            "get_campaign_links",
            "get_campaign_messages",
            "list_automations",
            "list_contact_automations",
            "get_contact_automation",
            "list_deals",
            "get_deal",
            "list_deal_pipelines",
            "get_deal_pipeline",
            "list_deal_activities",
            "list_email_activities",
            "list_custom_object_schemas",
            "list_custom_object_records",
        ),
        # None of its documented tools sends or schedules a campaign or broadcast; these names,
        # after its others', make one it adds wait on a launch card. The arguments' names aren't
        # published. Adding a contact to an automation is refused by the sales policy.
        launches=(
            LaunchAction("send_campaign", campaign="campaign_id"),
            LaunchAction("schedule_campaign", campaign="campaign_id"),
            LaunchAction("send_broadcast", campaign="campaign_id", called="broadcast"),
            LaunchAction("schedule_broadcast", campaign="campaign_id", called="broadcast"),
        ),
        # The user groups and who may see a list are the account admin's; changing a pipeline
        # changes who may reach it.
        never=("list_groups", "create_list_group_permission", "update_deal_pipeline"),
    ),
    App(
        id="copper",
        name="Copper",
        what="People, companies, leads, deals",
        shelf="crm",
        # Copper's Developer API (developer.copper.com, 2026-10-12); Copper has no MCP server. Its
        # sign-in is for an app Copper registers by email (partners@copper.com), with one scope
        # for the whole API; its token never runs out and comes with no refresh token. Every
        # request names the API's application, as Copper's Requests page asks of each (its OAuth
        # page's example names only the token).
        route=ApiRoute(
            "https://api.copper.com/developer_api/v1",
            hosts=("api.copper.com",),
            sign_in=EsoteriasApp(
                authorize_url="https://app.copper.com/oauth/authorize",
                token_url="https://app.copper.com/oauth/token",
                scopes=("developer/v1/all",),
                secrets=("ATLAS_COPPER_CLIENT_ID", "ATLAS_COPPER_CLIENT_SECRET"),
            ),
            headers={"X-PW-Application": "developer_api"},
        ),
        connects_by="sign_in",
        reads=(
            "your people, companies, leads, opportunities, projects and tasks, and the activity"
            " logged on them"
        ),
        may_change="Changes to your records, tasks and logged activity you ask for",
        # `GET /users/me`: Copper's own user id for "me", the rep signed in.
        who_signed_in=WhoSignedIn(
            "getUser", account=("id",), address="email", name=("name",), arguments={"id": "me"}
        ),
        # Its catalogue's reads (`catalogues/copper.json`), its searches among them, but its users.
        free=(
            "getAccount",
            "getActivity",
            "getCompany",
            "getCompanyActivities",
            "getCustomActivityType",
            "getCustomFieldDefinition",
            "getFile",
            "getLead",
            "getLeadActivities",
            "getOpportunity",
            "getOpportunityActivities",
            "getPerson",
            "getPersonActivities",
            "getPersonByEmail",
            "getProject",
            "getRelatedItems",
            "getRelatedItemsByType",
            "getTask",
            "listActivityTypes",
            "listContactTypes",
            "listCustomActivityTypes",
            "listCustomFieldDefinitions",
            "listCustomerSources",
            "listFieldLayoutByEntityType",
            "listFiles",
            "listLeadStatuses",
            "listLossReasons",
            "listPipelineStages",
            "listPipelineStagesInPipeline",
            "listPipelines",
            "listRelatedLinks",
            "listTags",
            "searchActivities",
            "searchCompanies",
            "searchLeads",
            "searchOpportunities",
            "searchPeople",
            "searchProjects",
            "searchTasks",
        ),
        # Each record's delete and unrelating two; its users; and the account's custom fields
        # and activity types, which are its admins' settings.
        never=(
            "deleteActivity",
            "deleteCompany",
            "deleteCustomFieldDefinition",
            "deleteLead",
            "deleteOpportunity",
            "deletePerson",
            "deleteProject",
            "deleteRelatedLink",
            "deleteTask",
            "unrelateRecord",
            "listUsers",
            "getUser",
            "createCustomFieldDefinition",
            "updateCustomFieldDefinition",
            "createCustomActivityType",
            "updateCustomActivityType",
        ),
    ),
    App(
        id="nutshell",
        name="Nutshell",
        what="Companies, people and leads",
        shelf="crm",
        # Nutshell's REST API (developers.nutshell.com, 2026-10-12): HTTP Basic auth, a user's
        # login email its user name and an API key its password. Its MCP server only reads and
        # its REST sign-in reaches only a read scope, so Atlas takes a key. Its docs disagree on
        # which plans have the API, so the tile names none.
        route=ApiRoute(
            "https://app.nutshell.com/rest",
            hosts=("app.nutshell.com",),
            auth="basic",
            login="email",
        ),
        connects_by="key",
        reads="your companies, people and leads, their activity, notes and tasks, and your"
        " pipelines",
        may_change="Changes to your records, tasks, notes and activity you ask for",
        # Nutshell publishes no read of the user a key is for; its answers name the instance,
        # and the login email the rep gives travels with the key.
        who_signed_in=None,
        key_help=KeyHelp(
            words="In Nutshell, open Setup, then API keys, and create a key. Paste it here with"
            " the email you sign in to Nutshell with.",
            link="https://app.nutshell.com/setup/api-key",
        ),
        # Its pipelines: every instance has one, and each answer names the instance asked.
        key_check=KeyCheck("getListOfPipelines", account=("meta.instanceId",)),
        settings=(
            AppSetting(
                id="email",
                label="Your Nutshell login email",
                help="Nutshell takes your key together with the email you sign in with.",
                kind="text",
                asked="with_key",
            ),
        ),
        # Its catalogue's reads (`catalogues/nutshell.json`) but its users and invoices.
        free=(
            *("getAccount", "getActivities", "getActivity", "getActivityTypes", "getAllForms"),
            *("getAllStagesAssociatedWithLead", "getApplicableCustomFields"),
            *("getApplicableCustomFieldsForLeads", "getCSVExportOfLeadMovementsThroughPipeline"),
            *("getCompetitor", "getContact", "getContactCustomFields", "getCustomFields"),
            *("getDashboardFieldDefinitions", "getDeletionEvents", "getEmail"),
            *("getFieldsForAccount", "getFieldsForContact", "getFieldsForLead", "getForm"),
            *("getFormField", "getInstallmentsForLead", "getLead", "getLeadCompetitorRelationship"),
            *("getLeadCustomFields", "getLeadOutcome", "getLeadProduct", "getLeadProducts"),
            *("getListItemsForAllAccounts", "getListItemsForAllContacts"),
            *("getListItemsForAllLeads", "getListOfAccountTypes", "getListOfAccounts"),
            *("getListOfAudiences", "getListOfCompetitors", "getListOfContacts"),
            *("getListOfCustomFields", "getListOfEditions", "getListOfEvents"),
            *("getListOfIndustries", "getListOfLeadCompetitorRelationships"),
            *("getListOfLeadOutcomes", "getListOfLeads", "getListOfMarkets", "getListOfNotes"),
            *("getListOfPipelines", "getListOfQuotes", "getListOfSources", "getListOfStages"),
            *("getListOfTags", "getListOfTasks", "getListOfTerritories", "getMarket", "getNote"),
            *("getProduct", "getProductCategory", "getQuote", "getReportsForLead"),
            *("getSavedFilters", "getSingleEdition", "getSingleIndustry", "getTask"),
            *("getTasksAndSalesProcessSteps", "listAllProductCategories", "listOrSearchProducts"),
        ),
        # Its deletes, though Nutshell keeps what they delete for 30 days; its users; the
        # account's custom fields, its admins' settings; and its invoices, which its names'
        # rules refuse anyway (Atlas sends no invoice).
        never=(
            *("deleteAccount", "deleteContact", "deleteLead", "deleteLeadCompetitorRelationship"),
            *("deleteNote", "deleteProduct", "deleteProductOnLead", "deleteSource", "deleteTag"),
            "deleteTask",
            *("getListOfUsers", "getUser"),
            *("createAccountsCustomField", "createContactsCustomField", "createLeadsCustomField"),
            *("getListOfInvoices", "getInvoice", "updateStatusOfInvoice", "createInvoiceFromQuote"),
        ),
    ),
    App(
        id="intercom",
        name="Intercom",
        what="Your customers' conversations and help articles",
        shelf="crm",
        # Intercom's US server; a workspace in its EU region answers at mcp.eu.intercom.com.
        route=McpRoute("https://mcp.intercom.com/mcp", scopes=("mcp", "operator")),
        connects_by="sign_in",
        reads="your customers' conversations, contacts and companies, and your help articles",
        may_change="Internal notes and help articles you ask for",
        # Intercom's server has no read of who signed in.
        who_signed_in=None,
        switched_off=(
            "Intercom's MCP server takes only the sign-in addresses on its allowlist (2026-10-15),"
            " until Intercom adds Atlas's."
        ),
        free=(
            *("search", "fetch", "search_conversations", "get_conversation", "search_contacts"),
            *("get_contact", "list_companies", "get_company", "list_articles", "search_articles"),
            "get_article",
        ),
    ),
)
