"""The people and email finders of the apps table (`atlas.apps`), on the Connectors page's Find
people shelf, in the order it lists them: those reached through their MCP servers here, then those
reached through their own APIs (`apps_find_people_api`)."""

from atlas.apps_entry import (
    App,
    BalanceRead,
    CampaignStatus,
    Cap,
    CreditAction,
    KeyCheck,
    KeyHelp,
    LaunchAction,
    McpRoute,
    WhoSignedIn,
)
from atlas.apps_find_people_api import API_FINDERS

# Hunter's read of one sequence, which names it on its launch card (`Get-Sequence`, a free read
# by the names of its other reads, never checked live); its status is never asked.
_SEQUENCE = CampaignStatus("Get-Sequence", campaign="id", status="status", quiet=(), name="name")
# Prospeo charges 10 credits for a mobile, its email with it, when either argument asks for one.
_PROSPEO_MOBILE = {"enrich_mobile": 10.0, "only_verified_mobile": 10.0}
# Lusha charges a contact's phone 5 credits rather than its email's 1 (its Unified Credits plan's
# `revealPhones`, by its API's name: docs.lusha.com/v2/prospecting/enrich-contacts, 2026-10-12).
_LUSHA_PHONE = {"revealPhones": 5.0}
# What LeadMagic's calls cost where no one figure says it (leadmagic.io/docs/mcp/tools,
# 2026-10-12).
_LEADMAGIC_IN_WORDS = {
    "account_intel": "about 2 to 58 credits, by the sections it includes (preview_cost says)",
    "enrich_contact": "about 1 to 20 credits, by what it finds (preview_cost says)",
    "find_decision_makers": "up to about 11 credits a run",
    "find_people_by_role": "2 credits for each person it matches by role, or, falling back to a"
    " people search, 1 for each of up to 10 it returns",
    "search_people": "1 credit for each person it returns, 1 more for each email and 5 for each"
    " mobile with them",
    "find_jobs": "1 credit for each job it returns, none when it finds none",
    "search_google_ads": "1 credit for each ad it returns, none when it finds none",
    "search_meta_ads": "1 credit for each ad it returns, none when it finds none",
    "search_facebook_ads": "1 credit for each ad it returns, none when it finds none",
    "search_b2b_ads": "1 credit, and 1 more for each ad it returns",
    # Its local-leads search runs as a bulk job, paid before it starts (research.md).
    "find_local_leads": "200 credits up front, as the job starts, whatever it finds",
    "submit_bulk_job": "credits for each row, by the enrichment it runs (preview_cost says)",
    "submit_detected_bulk_job": "credits for each row, by the enrichment it runs (preview_cost"
    " says)",
    "run_sheet_column": "credits for each row it fills, by the column's credit tier (it quotes a"
    " run over 5 credits first)",
    "set_sheet_column_auto_run": "credits for each row the column runs on from then on, by its"
    " credit tier, every time rows are added",
}
# What a Bouncer list check costs: a credit an address, none for an unknown answer.
_BOUNCER_LIST = "1 credit for each address it checks, none for one whose answer is unknown"
# What Lusha's prospecting search costs, which its docs say two ways (2026-10-12).
_LUSHA_SEARCH = (
    "nothing by Lusha's prospecting docs, though its billing FAQ charges a search for each result,"
    " and a signal filter for each signal type that returns results"
)

FIND_PEOPLE_APPS: tuple[App, ...] = (
    App(
        id="hunter",
        name="Hunter",
        what="Finds work emails, on your credits",
        shelf="find_people",
        # Hunter's metadata names `https://hunter.io` as its sign-in server (2026-10-11).
        route=McpRoute("https://mcp.hunter.io/mcp", scopes=("read", "write")),
        connects_by="sign_in",
        reads="people and their emails at a company, your leads and lists, and your credits",
        may_change=(
            "Changes to your leads and lists you ask for, email lookups, which spend your"
            " credits, and sequences, which start only on your yes"
        ),
        # Old Atlas's name for Hunter's account tool, which answers as `GET /v2/account` does.
        who_signed_in=WhoSignedIn(
            "Get-Account-Details",
            account=("team_id", "email"),
            address="email",
            name=("first_name", "last_name"),
        ),
        # Hunter's server lists about 100 tools; their names are old Atlas's (never checked
        # live), and those of sequences' reads follow its other reads' names. Free per Hunter's
        # API reference (hunter.io/openapi.json, 2026-10-11): the account and its usage,
        # Discover (Find-Companies), Email-Count, leads and lists, saved searches, sequences.
        free=(
            "Get-Account-Details",
            "Get-Usage",
            "Find-Companies",
            "Email-Count",
            "List-Leads",
            "Get-Lead",
            "Lead-Exists",
            "List-Leads-Lists",
            "Get-Leads-List",
            "List-Custom-Attributes",
            "List-Company-Lists",
            "Get-Company-List",
            "List-Saved-Searches",
            "Get-Saved-Search",
            "List-Sequences",
            "Get-Sequence",
            "List-Sequence-Recipients",
        ),
        # Free per Hunter's API reference (hunter.io/openapi.json, 2026-10-12: leads and leads
        # lists; a sequence, created as a draft that sends nothing until it is started, and
        # paused, which stops its emails), by the names of old Atlas's reads and of Hunter's
        # documented Create-Sequence (hunter.io/agents.md), never checked live. Its custom
        # attributes are schema, which the sales policy refuses.
        changes=(
            "Create-Lead",
            "Update-Lead",
            "Upsert-Lead",
            "Create-Leads-List",
            "Update-Leads-List",
            "Create-Sequence",
            "Pause-Sequence",
        ),
        # Deleting leads in bulk and Hunter's API keys are refused by their names. Pushing leads
        # writes them into the rep's CRM, another product Atlas can't see the outcome in, and
        # feedback reaches Hunter's people.
        never=("Push-Leads-To-CRM", "Report-API-Feedback"),
        # A sequence sends from the rep's connected email account as soon as it starts, and to
        # people added while it is sending "shortly after your API call" (research.md), as it
        # does again once a paused one resumes. Start-Sequence is Hunter's documented name
        # (hunter.io/agents.md, 2026-10-12); the others follow Hunter's API reference
        # (`addSequenceRecipients`: its `emails` and `lead_ids`; `resumeSequence`), never
        # checked live.
        launches=(
            LaunchAction("Start-Sequence", campaign="id", called="sequence", named_by=_SEQUENCE),
            LaunchAction(
                "Add-Sequence-Recipients",
                campaign="id",
                people=("emails", "lead_ids"),
                called="sequence",
                named_by=_SEQUENCE,
            ),
            LaunchAction(
                "Resume-Sequence", campaign="sequence_id", called="sequence", named_by=_SEQUENCE
            ),
        ),
        # Hunter's costs (help.hunter.io "What is a credit?", 2026-10-12), by old Atlas's tool
        # names: a found email 1, nothing when none is found; a domain search 1 for each 1-10
        # emails it returns (`limit`, 10 when left out); a verification 0.5; an enrichment 0.2,
        # only when it answers the person's or company's core facts. Anything else the sheet
        # doesn't list (Find-People among them: its cost isn't published) has an unknown
        # estimate.
        credits=(
            CreditAction("Email-Finder", 1, only_on_result=True),
            CreditAction(
                "Domain-Search",
                1,
                items="limit",
                only_on_result=True,
                items_per_charge=10,
                person_lookup=False,
            ),
            CreditAction("Email-Verifier", 0.5),
            CreditAction("Person-Enrichment", 0.2, only_on_result=True),
            CreditAction("Company-Enrichment", 0.2, only_on_result=True, person_lookup=False),
            CreditAction("Combined-Enrichment", 0.2, only_on_result=True),
        ),
        # Hunter counts its searches, finds and verifications in one pool of credits.
        balance=BalanceRead("Get-Account-Details", credits_left="requests.credits.available"),
    ),
    App(
        id="prospeo",
        name="Prospeo",
        what="Finds people and emails, on your credits",
        shelf="find_people",
        # Prospeo's MCP server has no path. Its metadata names the host as its sign-in server,
        # whose metadata, served there, names prod.prospeo.io as its issuer and the one scope
        # `mcp` (2026-10-12).
        route=McpRoute(
            "https://mcp.prospeo.io", scopes=("mcp",), issuer_named="https://prod.prospeo.io"
        ),
        connects_by="sign_in",
        reads="people and companies by your filters, their emails and mobiles, and your credits",
        may_change="Lookups and searches, which spend your credits only on your yes",
        # Prospeo's account read says no one's email: Prospeo keeps one connection.
        who_signed_in=None,
        # Prospeo's eight tools (prospeo.io/api-docs/mcp and its server's own descriptions,
        # 2026-10-12), each annotated read-only, those that spend credits too.
        free=("search_suggestions", "get_account_info"),
        # An email 1 credit, a mobile 10 (its email with it), nothing when no one is matched; up
        # to 25 a bulk call (`data`); a company 1 when matched; a search 1 a page of up to 25
        # results, only when the page returns some.
        credits=(
            CreditAction("enrich_person", 1, only_on_result=True, costlier_when=_PROSPEO_MOBILE),
            CreditAction(
                "bulk_enrich_person",
                1,
                items="data",
                only_on_result=True,
                costlier_when=_PROSPEO_MOBILE,
            ),
            CreditAction("enrich_company", 1, only_on_result=True, person_lookup=False),
            CreditAction(
                "bulk_enrich_company", 1, items="data", only_on_result=True, person_lookup=False
            ),
            CreditAction("search_person", 1, only_on_result=True, person_lookup=False),
            CreditAction("search_company", 1, only_on_result=True, person_lookup=False),
        ),
        # Its account read answers Prospeo's `/account-information` inside `data`.
        balance=BalanceRead("get_account_info", credits_left="remaining_credits"),
    ),
    App(
        id="rocketreach",
        name="RocketReach",
        what="Finds people's emails and phones",
        shelf="find_people",
        # RocketReach's metadata names its host as the resource, rocketreach.co as its sign-in
        # server and the one scope `rocketreach:read` (2026-10-12).
        route=McpRoute("https://mcp.rocketreach.co/mcp", scopes=("rocketreach:read",)),
        connects_by="sign_in",
        reads="people and companies by name, title or company, and their emails and phones",
        may_change="Contact and company lookups and email checks, which spend your credits only"
        " on your yes",
        # Its account read says who the rep is, but its answer holds the account's raw API key,
        # which Atlas never asks for: RocketReach keeps one connection, and has no balance read.
        who_signed_in=None,
        # RocketReach's tools (docs.rocketreach.co/reference/mcp-tools, 2026-10-12): its searches
        # and a pending lookup's status cost nothing.
        free=("person_search", "company_search", "check_person_status", "ping"),
        never=("account",),
        # A person lookup spends 1 lookup credit (and an export, counted apart), with its company
        # the same; a company lookup 1 company export; an email check 1 verification credit,
        # refunded when the answer is unknown.
        credits=(
            CreditAction("person_lookup", 1),
            CreditAction("profile_company_lookup", 1),
            CreditAction("company_lookup", 1, person_lookup=False),
            CreditAction("email_verify", 1),
        ),
    ),
    App(
        id="anymailfinder",
        name="Anymail Finder",
        what="Finds verified work emails",
        shelf="find_people",
        # Its metadata names api.anymailfinder.com as its sign-in server and the one scope `mcp`,
        # and grants only codes: no refresh token (2026-10-12). A connection lasts twelve months
        # (help.anymailfinder.com).
        route=McpRoute("https://api.anymailfinder.com/mcp", scopes=("mcp",), refreshes=False),
        connects_by="sign_in",
        reads="a person's or a decision maker's verified email, a company's emails, and your"
        " credits",
        may_change="Email lookups and checks, which spend your credits only on your yes",
        # Its account read's answer on its hosted server isn't published (its own tool package
        # answers the account's email; the hosted one says more): one connection.
        who_signed_in=None,
        # Tool names from Anymail Finder's own MCP server package (@anymailfinder/mcp-server
        # 1.0.8); costs from anymailfinder.com/integrations/mcp (2026-10-12): a person 1 and a
        # decision maker 2, a company's emails 1 a search, each only when a verified email is
        # found; a check 0.2 whatever it answers. Reporting a bad email reaches its people.
        free=("get_account_info",),
        never=("report_bad_email",),
        credits=(
            CreditAction("find_person_email", 1, only_on_result=True),
            CreditAction("find_email_by_linkedin", 1, only_on_result=True),
            CreditAction("find_decision_maker", 2, only_on_result=True, person_lookup=False),
            CreditAction("find_company_emails", 1, only_on_result=True, person_lookup=False),
            CreditAction("verify_email", 0.2),
        ),
        balance=BalanceRead("get_account_info", credits_left="credits_left"),
    ),
    App(
        id="findymail",
        name="Findymail",
        what="Finds verified emails and phones",
        shelf="find_people",
        # Its metadata names app.findymail.com as its sign-in server and the one scope `mcp:full`
        # (2026-10-12).
        route=McpRoute("https://mcp.findymail.com/mcp", scopes=("mcp:full",)),
        connects_by="sign_in",
        reads="people's verified emails and phones, companies and their technologies, your"
        " contact lists and your credits",
        may_change="Changes to your contact lists you ask for, and lookups, which spend your"
        " credits only on your yes",
        who_signed_in=None,
        # Findymail publishes no tool list: these names follow its API's
        # (app.findymail.com/docs, 2026-10-12), never checked live, and a wrong guess runs on a
        # cost card with an unknown cost. Deleting lists, exclusions and monitors is refused by
        # name.
        free=("get_credits", "get_lists", "get_contacts", "search_technologies"),
        changes=("create_list", "update_list"),
        # An email 1 credit and a phone 10, only when found; a check 1 verification credit; a
        # company 1 and its technologies 1, only when found; employees 1 each found (`count`);
        # an IntelliMatch search 1 for each email found (`limit`).
        credits=(
            CreditAction("find_email", 1, only_on_result=True),
            CreditAction("find_email_from_linkedin", 1, only_on_result=True),
            CreditAction("find_phone", 10, only_on_result=True),
            CreditAction("verify_email", 1),
            CreditAction("get_company", 1, only_on_result=True, person_lookup=False),
            CreditAction(
                "find_employees", 1, items="count", only_on_result=True, person_lookup=False
            ),
            CreditAction("lookup_technologies", 1, only_on_result=True, person_lookup=False),
            CreditAction(
                "search_leads", 1, items="limit", only_on_result=True, person_lookup=False
            ),
        ),
        balance=BalanceRead("get_credits", credits_left="credits"),
    ),
    App(
        id="lusha",
        name="Lusha",
        what="Finds people and companies, with buying signals",
        shelf="find_people",
        # Lusha's MCP server is at its host's root (`/mcp` answers 404). Its metadata names
        # auth.lusha.com as its sign-in server and the one scope `mcp` (2026-10-12).
        route=McpRoute("https://mcp.lusha.com", scopes=("mcp",)),
        connects_by="sign_in",
        reads="people and companies by your filters, their emails and phones, buying signals,"
        " your recommendations and tables, and your credits",
        may_change="Changes to your tables you ask for, and lookups, which spend your credits only"
        " on your yes",
        # Its account usage says no one's email: Lusha keeps one connection.
        who_signed_in=None,
        switched_off=(
            "Lusha's API legal notice: no product may give access to the Lusha API without Lusha's"
            " written consent; its Terms (6) send no Lusha data to an External AI System (old"
            " Atlas's terms review, 2026-09-29)."
        ),
        # Lusha's 50 tools (docs.lusha.com/mcp/tools, 2026-10-12): its filter values, account
        # usage, and its tables' and bulk jobs' listings, free per its billing FAQ.
        free=(
            *("prospecting_contact_filters", "prospecting_company_filters"),
            *("signals_contact_filters", "signals_company_filters"),
            *("recommendations_contacts_filters", "recommendations_companies_filters"),
            *("account_usage", "table_list", "table_status", "table_list_columns"),
            *("table_columns_catalog", "contacts_enrich_job_list", "contacts_enrich_job_status"),
            "get_supported_integrations",
        ),
        # Creating and changing a table and its columns costs nothing; running a column, reading
        # its rows and adding companies to it do.
        changes=("table_create", "table_update", "table_add_columns"),
        # Deleting tables and taking rows or columns out of one; its plans and credit packs; and
        # connecting the rep's CRM (its admin's) or pushing into it, another product Atlas can't
        # see the outcome in. Its top-up and its secret's regeneration are refused by their names,
        # and its webhooks by their word, whatever Lusha calls them.
        never=(
            *("table_delete", "table_remove_entities", "table_remove_column", "purchase_options"),
            *("connect_crm", "export_contacts_to_crm", "export_companies_to_crm"),
        ),
        never_words=("webhook", "webhooks"),
        # A contact's email 1 credit and its phone 5, a company 1, each charged at least 1 even
        # when nothing comes back (research.md); the arguments are its API's.
        credits=(
            CreditAction("contacts_search", 1, items="contacts", costlier_when=_LUSHA_PHONE),
            CreditAction(
                "prospecting_contact_enrich", 1, items="contactIds", costlier_when=_LUSHA_PHONE
            ),
            CreditAction("companies_search", 1, items="companies"),
            CreditAction("prospecting_company_enrich", 1, items="companyIds"),
            CreditAction("prospecting_contact_search", None, in_words=_LUSHA_SEARCH),
            CreditAction("prospecting_company_search", None, in_words=_LUSHA_SEARCH),
        ),
        # As Lusha's `GET /v3/account/usage` answers (docs.lusha.com/api-reference/account/usage).
        balance=BalanceRead("account_usage", credits_left="credits.remaining"),
    ),
    App(
        id="leadmagic",
        name="LeadMagic",
        what="Finds work emails and mobiles",
        shelf="find_people",
        # LeadMagic's MCP server takes only a sign-in. Its metadata names Clerk's server at
        # clerk.leadmagic.io and the scope `mcp_all`; a refresh token comes only with
        # `offline_access` (its server card's token policy, 2026-10-12).
        route=McpRoute("https://mcp.leadmagic.io/mcp", scopes=("mcp_all", "offline_access")),
        connects_by="sign_in",
        reads="people's work emails, mobiles and profiles, companies' funding, competitors,"
        " technologies, jobs and ads, your sheets and your credits",
        may_change="Changes to your sheets you ask for, and lookups and enrichments, which spend"
        " your credits only on your yes",
        who_signed_in=None,
        switched_off=(
            "LeadMagic's Terms, 11.2 and 11.5: access to its API through a third party needs"
            " LeadMagic's written consent, and its results may not be kept to save asking again"
            " (old Atlas's terms review, 2026-09-29)."
        ),
        # LeadMagic's 85 tools (leadmagic.io/docs/mcp/tools and /sheets-tools, its server card's
        # list, 2026-10-12): its balance, usage, cost preview and job catalogs, free; bulk jobs'
        # and sheets' reads; and drafting or parsing a sheet's request, which sends nothing.
        free=(
            *("check_credit_balance", "get_account_analytics", "preview_cost"),
            *("get_job_search_catalogs", "list_bulk_jobs", "get_bulk_job_status"),
            *("get_bulk_job_rows", "list_sheets", "get_sheet", "read_sheet_rows"),
            *("get_sheet_stats", "list_sheet_column_fields", "list_sheet_runs", "get_sheet_run"),
            *("list_sheet_run_rows", "list_sheet_http_requests", "get_sheet_http_request"),
            *("export_sheet_recipe", "draft_sheet_http_request", "parse_sheet_http_request"),
            "draft_sheet_ai_prompt",
        ),
        # A sheet's rows, cells and columns, which fill nothing and spend nothing until a run.
        changes=(
            *("create_sheet", "add_sheet_rows", "set_sheet_cells", "add_sheet_column"),
            *("add_sheet_columns", "update_sheet_column", "configure_sheet_column"),
            *("reorder_sheet_columns", "extract_sheet_json_field", "restore_sheet_rows"),
            *("restore_sheet_column", "pause_sheet_run"),
        ),
        # Deleting a sheet's rows or columns, and archiving a sheet (`update_sheet` does); a
        # sheet's requests to other services with the rep's stored keys, and recipes that set
        # them up; and, as old Atlas left them out, pushing rows to and importing from the rep's
        # cloud, CRM and sequencer. Deleting suppression lists and budgets is refused by name.
        never=(
            *("delete_sheet_rows", "delete_sheet_column", "update_sheet"),
            *("test_sheet_http_request", "save_sheet_http_request", "update_sheet_http_request"),
            *("import_sheet_recipe", "push_cloud_rows", "import_cloud_crm"),
            "import_cloud_sequencer",
        ),
        # Its costs (leadmagic.io/docs/mcp/tools and /docs/v1/credits, 2026-10-12): misses are
        # free, a check charges a definite answer, and where one call's cost is a range or per
        # result the words say so.
        credits=(
            CreditAction("validate_work_email", 0.25),
            CreditAction("find_work_email", 1, only_on_result=True),
            CreditAction("b2b_profile_to_work_email", 1, only_on_result=True),
            CreditAction("linkedin_profile_to_work_email", 1, only_on_result=True),
            CreditAction("find_mobile_number", 5, only_on_result=True),
            CreditAction("search_profile", 1, only_on_result=True),
            CreditAction("email_to_b2b_profile", 10, only_on_result=True),
            CreditAction("find_personal_email", 2, only_on_result=True),
            CreditAction("detect_job_change", 3),
            CreditAction("find_company_employees", 1, items="limit", only_on_result=True),
            CreditAction("research_account", 2),
            CreditAction("enrich_company", 1, only_on_result=True, person_lookup=False),
            CreditAction("find_company_funding", 4, only_on_result=True),
            CreditAction("list_company_competitors", 5, only_on_result=True),
            CreditAction("get_company_technographics", 1, only_on_result=True),
            CreditAction("search_companies", 1, items="limit", only_on_result=True),
            CreditAction("find_lookalike_companies", 1, only_on_result=True),
            CreditAction("get_company_hiring_signals", 1),
            CreditAction("get_b2b_ad_details", 2),
            *(
                CreditAction(action, None, in_words=words)
                for action, words in _LEADMAGIC_IN_WORDS.items()
            ),
        ),
        balance=BalanceRead("check_credit_balance", credits_left="credits"),
    ),
    App(
        id="dropcontact",
        name="Dropcontact",
        what="Fills in missing work emails",
        shelf="find_people",
        # Its metadata, only at its address's path (where `/mcp/` sends it), names its host with a
        # closing slash as its sign-in server, and these scopes (2026-10-12).
        route=McpRoute(
            "https://mcp.dropcontact.com/mcp", scopes=("openid", "email", "offline_access")
        ),
        connects_by="sign_in",
        reads="people's verified work emails and phones, their companies, and your credits",
        may_change="Enrichments and email checks, which spend your credits only on your yes",
        who_signed_in=None,
        switched_off=(
            "Dropcontact's Terms: its service is for strictly personal use, and 12.1 bars"
            " commercial prospecting (old Atlas's terms review, 2026-09-29)."
        ),
        # Dropcontact publishes no tool list: these names are its server's as old Atlas called
        # them and as a hosted copy of it lists them (scalekit.com, 2026-10-12), never checked
        # live. A request is asked, then its result fetched; the credits answer is its API's
        # (`credits_left`, developer.dropcontact.com).
        free=("check_credits", "retrieve_enrichment_result"),
        # An enrichment 1 credit, only when it finds a verified email; a check 1.
        credits=(
            CreditAction("submit_contact_enrichment_by_name", 1, only_on_result=True),
            CreditAction("submit_contact_enrichment_by_full_name", 1, only_on_result=True),
            CreditAction("submit_contact_enrichment_by_linkedin", 1, only_on_result=True),
            CreditAction("submit_email_validation", 1),
        ),
        balance=BalanceRead("check_credits", credits_left="credits_left"),
    ),
    App(
        id="bouncer",
        name="Bouncer",
        what="Checks addresses before you send",
        shelf="find_people",
        # Its metadata names api.usebouncer.com as its sign-in server and the one scope `bouncer`
        # (2026-10-12); the rep picks one of their organizations as they sign in.
        route=McpRoute("https://api.usebouncer.com/mcp", scopes=("bouncer",)),
        connects_by="sign_in",
        reads="whether an email address or a domain takes mail, a list's toxic addresses, and"
        " your credits",
        may_change="Email, list and domain checks, which spend your credits only on your yes",
        # Each sign-in is for the one organization the rep picks: Bouncer keeps one connection.
        who_signed_in=None,
        switched_off=(
            "Bouncer's Anti-Spam Policy: it checks only addresses that opted in, never bought,"
            " harvested or generated lists, and its Terms bar automated, revenue-generating use"
            " (old Atlas's terms review, 2026-09-29)."
        ),
        # Bouncer's 9 tools (usebouncer.com/email-verification-mcp-server, 2026-10-12): a batch's
        # and a toxicity list's status and results, and the credits, free; its API's deletes
        # aren't among them and are refused by name.
        free=("check_batch_status", "get_batch_results", "get_toxicity_results", "check_credits"),
        # A check 1 credit, none when the answer is unknown (docs.usebouncer.com, 2026-10-12); a
        # domain 1. A toxicity list's cost isn't published.
        credits=(
            CreditAction("verify_email", 1),
            CreditAction("verify_domain", 1),
            CreditAction("verify_emails_sync", None, in_words=_BOUNCER_LIST),
            CreditAction("create_batch", None, in_words=_BOUNCER_LIST),
        ),
        # Its API's `GET /v1.1/credits` answer.
        balance=BalanceRead("check_credits", credits_left="credits"),
    ),
    App(
        id="signalhire",
        name="SignalHire",
        what="Finds people by title, company and place",
        shelf="find_people",
        # SignalHire's MCP server takes the rep's API key as its bearer and nothing else; its
        # sign-in (Auth0's) is for Claude's and ChatGPT's listings alone
        # (docs.signalhire.com/mcp-server, 2026-10-12).
        route=McpRoute("https://mcp.signalhire.services/mcp"),
        connects_by="key",
        reads="people by title, company and place, their profiles, companies, and your credits",
        may_change="Contact and company reveals, which spend your credits only on your yes",
        # A key says nothing of whose it is: SignalHire keeps one connection.
        who_signed_in=None,
        key_help=KeyHelp(
            words="In SignalHire, open API Integrations, create an API key if you have none, then"
            " copy it and paste it here.",
            link="https://www.signalhire.com/apiIntegrations",
        ),
        key_check=KeyCheck("check_balance"),
        # Switched on with SignalHire's written approval to Esoteria's Akash, by email
        # (2026-10-20; PR #92), over its Terms' 3.2, 4.1 and 7.3.
        # Its 11 tools (docs.signalhire.com/mcp-server, 2026-10-12): its searches and profiles
        # without contacts use a daily search quota, no credits; finding a company by name, the
        # two balances and its three lists of filter values are free. None of the 11 is one Atlas
        # never runs.
        free=(
            *("search_candidates_query", "scroll_search", "retrieve_person_no_contacts"),
            *("find_company", "check_balance", "check_without_contacts_credits"),
            *("get_available_levels", "get_available_departments", "get_available_industries"),
        ),
        # A contact reveal 1 contact credit for each person matched; a company's details 1 company
        # credit. Both refuse to spend until called with `spend_credits_confirmed` true.
        credits=(
            CreditAction(
                "retrieve_person_profile",
                1,
                items="items",
                only_on_result=True,
                balance=BalanceRead("check_balance", credits_left="credits"),
            ),
            CreditAction("get_company_info", 1),
        ),
        # Its balance read says contact credits alone, and no tool says company credits, so it has
        # no balance of its own: a company read's card shows none.
        balance=None,
        confirms_spending="spend_credits_confirmed",
        # Old Atlas held its search to 25 (it allows 100).
        caps=(Cap("search_candidates_query", "size", 25),),
    ),
    *API_FINDERS,
)
