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
        route=McpRoute("https://mcp.attio.com/mcp", scopes=("mcp", "offline_access", "openid")),
        connects_by="sign_in",
        reads=(
            "your people, companies, deals and lists, their notes and tasks, and the emails,"
            " meetings and calls on them"
        ),
        may_change="Changes to your records, lists, notes and tasks you ask for",
        # Attio's `whoami` answers in TOON with unpublished fields: Attio keeps one connection.
        who_signed_in=None,
        # Attio's answers are TOON, passed on as the text they are.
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
        # `update-list` also changes who may see a list.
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
        # Close's updates exist only at its destructive level, which includes the other two.
        route=McpRoute(
            "https://mcp.close.com/mcp", scopes=("mcp.write_destructive", "offline_access")
        ),
        connects_by="sign_in",
        reads="your leads, contacts, opportunities, tasks, notes and their activity",
        may_change="Changes to your leads, contacts, opportunities, tasks and notes you ask for",
        # How Close's `org_info` answer is laid out isn't published: Close keeps one connection.
        who_signed_in=None,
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
            # Calls and its voice agent phone people; workflows (Close's sequences) email people.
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
        # folk gives a refresh token only with `offline_access`.
        route=McpRoute("https://mcp.folk.app/mcp", scopes=("openid", "offline_access")),
        connects_by="sign_in",
        reads="your people, companies, deals, notes, tasks and interactions",
        may_change="Changes to your people, companies, deals, notes and tasks you ask for",
        who_signed_in=WhoSignedIn(
            "folk_get_current_user", account=("id",), address="email", name=("fullName",)
        ),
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
        # A change of a folk group's visibility resets its members.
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
        route=McpRoute("https://api.streak.com/mcp"),
        connects_by="sign_in",
        reads=(
            "your pipelines, boxes, contacts, organizations and their timelines (needs a Streak"
            " Pro plan or above)"
        ),
        may_change="Changes to your boxes, stages, fields, contacts and comments you ask for",
        # Streak publishes no tool list, so none known says who signed in.
        who_signed_in=None,
        free=("filter_boxes",),
        never=("feedback",),
    ),
    App(
        id="dayai",
        name="Day.ai",
        what="People and deals, with their meetings",
        shelf="crm",
        # Day.ai's registration gives a secret its token endpoint asks for.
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
        # How Day.ai's `whoami` answer is laid out isn't published: Day.ai keeps one connection.
        who_signed_in=None,
        switched_off=(
            "Day.ai's Acceptable Use Policy, (l): automated access needs Day.ai's prior written"
            " consent (old Atlas's terms review, 2026-09-29)."
        ),
        # Day.ai's widgets, which it calls read-only, add to a dashboard, so they aren't free.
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
        # docs/adr/2026-10-10-the-reps-request-authorizes-execution.md
        changes=("update_campaign_member", "send_email", "send_notification"),
        # Drafting a campaign for all its members (its default "launch" mode) mails its people.
        launches=(LaunchAction("draft_campaign_outreach", campaign="campaignId"),),
        never=(
            *("manage_workspace_members", "manage_workspace_instructions", "assistant_settings"),
            *("manage_skills", "activate_skill", "deactivate_skill"),
            *("open_email_sharing_rules", "connect_slack", "create_email_draft"),
            # A folder's tool deletes folders too, and a campaign's statuses' tool removes them.
            *("create_or_update_folder", "manage_campaign_member_statuses"),
            "remove_campaign_member",
        ),
    ),
    App(
        id="affinity",
        name="Affinity",
        what="People, companies, deals and who knows whom",
        shelf="crm",
        # Affinity's sign-in server registers no clients but reads Esoteria's client description.
        route=McpRoute("https://mcp.affinity.co/mcp", scopes=("mcp", "mcp.read", "offline_access")),
        connects_by="sign_in",
        reads=(
            "your people, companies, opportunities and lists, their notes, files, meetings and"
            " reminders, and who on your team knows whom (needs an Affinity Scale plan or above)"
        ),
        may_change=(
            "Changes to your people, companies, opportunities, lists, notes and reminders you ask"
            " for"
        ),
        # How Affinity's `get_current_user` answer is laid out isn't published: one connection.
        who_signed_in=None,
        switched_off=(
            "Affinity's Developer Agreement allows only the uses Affinity approves (2.1.1), no"
            " training AI on its data (3.4) and no sharing keys (3.9) (Esoteria's terms review,"
            " 2026-10-11)."
        ),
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
        # Each account's MCP server is at its own address, copied whole from its Settings, Developer
        # page.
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
        # None of its tools says who signed in: each account keeps one connection.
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
        # ActiveCampaign deletes nothing through its tools.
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
        # Names ActiveCampaign may add for sending a campaign, so one it adds waits on a launch
        # card.
        launches=(
            LaunchAction("send_campaign", campaign="campaign_id"),
            LaunchAction("schedule_campaign", campaign="campaign_id"),
            LaunchAction("send_broadcast", campaign="campaign_id", called="broadcast"),
            LaunchAction("schedule_broadcast", campaign="campaign_id", called="broadcast"),
        ),
        never=("list_groups", "create_list_group_permission", "update_deal_pipeline"),
    ),
    App(
        id="copper",
        name="Copper",
        what="People, companies, leads, deals",
        shelf="crm",
        # Copper has no MCP server; its sign-in is for an app Copper registers by email, with one
        # scope, and its token never runs out and comes with no refresh token.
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
        who_signed_in=WhoSignedIn(
            "getUser", account=("id",), address="email", name=("name",), arguments={"id": "me"}
        ),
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
        # Nutshell's MCP server only reads and its REST sign-in reaches only a read scope, so Atlas
        # takes a key: HTTP Basic auth, a login email its user name and the key its password.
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
        # Nutshell publishes no read of the user a key is for.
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
        # Nutshell keeps what its deletes delete for 30 days.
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
