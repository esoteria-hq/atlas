"""The people and email finders and checkers of the apps table (`atlas.apps`) reached through their
own APIs, on the Connectors page's Find people shelf after those reached through their MCP servers
(`apps_find_people`), in the order it lists them: Tomba, Icypeas, Blitz, and FullEnrich and
ZeroBounce, switched off."""

from atlas.apps_entry import (
    ApiRoute,
    App,
    AskedFor,
    BalanceRead,
    Cap,
    CreditAction,
    KeyCheck,
    KeyHelp,
    RegistersItself,
    WhoSignedIn,
)

# Tomba's balances, each its allowance less its use in its account read.
_TOMBA_SEARCHES = BalanceRead(
    "Account", credits_left="requests.domains.available", used="requests.domains.used"
)
_TOMBA_VERIFICATIONS = BalanceRead(
    "Account", credits_left="requests.verifications.available", used="requests.verifications.used"
)
_TOMBA_COUNTS = BalanceRead(
    "Account", credits_left="requests.count.available", used="requests.count.used"
)
_TOMBA_PHONE = {"enrich_mobile": 6.0}

_FULLENRICH_FIELDS = AskedFor(
    "enrich_fields",
    {"contact.work_emails": 1, "contact.personal_emails": 3, "contact.phones": 10},
)

API_FINDERS: tuple[App, ...] = (
    App(
        id="tomba",
        name="Tomba",
        what="Finds work emails and phones",
        shelf="find_people",
        # Tomba signs in with OAuth 2.0 at api.tomba.io, registering itself (PKCE, dynamic
        # registration). Its account read holds the account's API secret and a support chat token,
        # never passed on.
        route=ApiRoute(
            "https://api.tomba.io/v1",
            hosts=("api.tomba.io",),
            sign_in=RegistersItself(
                "https://api.tomba.io", scopes=("read", "search", "verify", "enrich", "leads")
            ),
            withheld=("secret_token", "intercom_user_jwt"),
        ),
        connects_by="sign_in",
        reads="people's work emails and phones, companies, your leads and lists, and your credits",
        may_change=(
            "Changes to your leads and lists you ask for, and lookups, which spend your credits"
            " only on your yes"
        ),
        who_signed_in=WhoSignedIn(
            "Account", account=("user_id",), address="email", name=("first_name", "last_name")
        ),
        # Tomba's usage and logs take no OAuth token, so its catalogue leaves them out.
        free=(
            "Account",
            "getRateLimits",
            "DomainStatus",
            "Technology",
            "getDomainSuggestions",
            "getLeads",
            "getLeadsLeadId",
            "getLeads_lists",
            "getLeads_listsListId",
            "getAttributes",
            "getAttributesAttributeId",
            "ListFlags",
            "listBulkJobs",
            "getBulkJob",
            "getBulkJobProgress",
            "estimateBulkJob",
            "getBulkJobHistory",
            "listBulkTypes",
            "getBulkStats",
        ),
        # Bulk jobs' credits are spent only when their results are first downloaded.
        changes=(
            "postLeads",
            "putLeadsLeadId",
            "postLeads_lists",
            "putLeads_listsListId",
            "postAttributes",
            "putAttributesAttributeId",
            "createBulkJob",
            "launchBulkJob",
            "renameBulkJob",
            "restoreBulkJob",
            "retryBulkJob",
        ),
        never=(
            "getKeys",
            "getKeysKeyId",
            "postKeys",
            "putKeysKeyId",
            "patchKeysKeyId",
            "deleteKeysKeyId",
            "getBulkWebhookSecret",
            "rotateBulkWebhookSecret",
            "deleteLeadsLeadId",
            "deleteLeads_listsListId",
            "deleteAttributesAttributeId",
            "deleteBulkJob",
            "archiveBulkJob",
            "cancelBulkJob",
            "CreateFlag",
        ),
        credits=(
            CreditAction("EmailFinder", 1, only_on_result=True, costlier_when=_TOMBA_PHONE),
            CreditAction(
                "DomainSearch",
                1,
                items="limit",
                items_per_charge=10,
                only_on_result=True,
                costlier_when={"enrich_mobile": 51.0},
                person_lookup=False,
            ),
            CreditAction("AuthorFinder", 1, only_on_result=True),
            CreditAction("LinkedinFinder", 1, only_on_result=True, costlier_when=_TOMBA_PHONE),
            CreditAction("EmailEnrichment", 1, only_on_result=True, costlier_when=_TOMBA_PHONE),
            CreditAction(
                "EmailVerifier",
                1,
                only_on_result=True,
                costlier_when=_TOMBA_PHONE,
                balance=_TOMBA_VERIFICATIONS,
            ),
            CreditAction("PhoneFinder", 5, only_on_result=True),
            CreditAction("PhoneValidator", 1),
            CreditAction("searchCompanies", 1, only_on_result=True, person_lookup=False),
            CreditAction(
                "Similar",
                1,
                items="limit",
                items_per_charge=10,
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction("PersonAPI", 1, only_on_result=True),
            CreditAction("CompanyAPI", 1, only_on_result=True, person_lookup=False),
            CreditAction("CombinedAPI", 2, only_on_result=True),
            CreditAction("EmailCount", 1, balance=_TOMBA_COUNTS, person_lookup=False),
            CreditAction("EmailFormat", 1, balance=_TOMBA_COUNTS, person_lookup=False),
            CreditAction("LocationCount", 1, balance=_TOMBA_COUNTS, person_lookup=False),
            CreditAction(
                "EmailSources",
                None,
                in_words="1 sources credit when Tomba finds where the address appears, from a"
                " balance its account read doesn't count down",
            ),
            CreditAction(
                "downloadBulkJob",
                None,
                in_words="credits for each row, by the bulk job's type, the first time its"
                " results are downloaded (estimateBulkJob says how many)",
            ),
        ),
        balance=_TOMBA_SEARCHES,
        # 10 is Tomba's own default: more results cost more credits each.
        caps=(Cap("DomainSearch", "limit", 10), Cap("Similar", "limit", 10)),
    ),
    App(
        id="icypeas",
        name="Icypeas",
        what="Finds work emails and profiles",
        shelf="find_people",
        # Icypeas's key alone is the `Authorization` header; its subscription read holds Stripe's
        # ids.
        route=ApiRoute(
            "https://app.icypeas.com/api",
            hosts=("app.icypeas.com",),
            auth="authorization",
            withheld=("customerId", "priceId", "lastInvoiceUrl", "checkoutSession"),
        ),
        connects_by="key",
        reads="people's work emails and profiles, companies, your searches and your credits",
        may_change="Email searches and checks, profile lookups and people and company searches,"
        " which spend your credits only on your yes",
        # A key says nothing of whose it is: Icypeas keeps one connection.
        who_signed_in=None,
        key_help=KeyHelp(
            words="In Icypeas, open API in the sidebar, switch API access on, then copy your key"
            " and paste it here.",
            link="https://app.icypeas.com",
        ),
        # Reading the user's latest search, which costs nothing.
        key_check=KeyCheck("readSearches", arguments={"mode": "single", "limit": 1}),
        # Icypeas's subscription read asks the user's login email, so it is no balance read.
        free=(
            *("readSearches", "readBulkSearches", "countPeople", "countCompanies"),
            "subscriptionInformation",
        ),
        credits=(
            CreditAction("emailSearch", 1, only_on_result=True),
            CreditAction("domainSearch", 1, only_on_result=True, person_lookup=False),
            CreditAction("emailVerification", 0.1),
            CreditAction("startBulkSearch", 1, items="data", only_on_result=True),
            CreditAction(
                "findPeople",
                0.02,
                items="pagination.size",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction(
                "findCompanies",
                0.02,
                items="pagination.size",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction("reverseEmailLookup", 10, only_on_result=True),
            CreditAction("reverseEmailLookups", 10, items="data", only_on_result=True),
            CreditAction("scrapeProfile", 1.5, only_on_result=True),
            CreditAction("scrapeCompany", 0.5, only_on_result=True, person_lookup=False),
            CreditAction("scrapeMany", 1.5, items="data", only_on_result=True),
            CreditAction("findProfileUrl", 1, only_on_result=True),
            CreditAction("findCompanyUrl", 1, only_on_result=True, person_lookup=False),
            CreditAction("findUrls", 1, items="data", only_on_result=True),
        ),
        # A people or company search returns up to 200 paid rows a page, so each is held to 100.
        caps=(
            Cap("findPeople", "pagination.size", 100),
            Cap("findCompanies", "pagination.size", 100),
        ),
    ),
    App(
        id="blitz",
        name="Blitz",
        what="Finds people, companies, emails, phones and jobs",
        shelf="find_people",
        route=ApiRoute(
            "https://api.blitz-api.ai",
            hosts=("api.blitz-api.ai",),
            auth="x_api_key",
        ),
        connects_by="key",
        reads="people and companies, work emails, US phones, job postings and your records left",
        may_change=(
            "People, company and job searches, email and phone lookups and enrichment, which spend"
            " your records only on your yes"
        ),
        who_signed_in=None,
        key_help=KeyHelp(
            words=(
                "In Blitz, open API Keys in your dashboard, copy your API key and paste it here."
            ),
            link="https://app.blitz-api.ai",
        ),
        key_check=KeyCheck("get_key_info", account=("id",)),
        free=("get_key_info",),
        credits=(
            CreditAction(
                "find_decision_maker",
                1,
                items="max_results",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction(
                "find_employees",
                1,
                items="max_results",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction(
                "search_people",
                1,
                items="max_results",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction(
                "search_companies",
                1,
                items="max_results",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction(
                "find_hiring_companies",
                1,
                items="max_results",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction(
                "find_companies_by_people",
                1,
                items="max_results",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction(
                "search_jobs",
                1,
                items="max_results",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction(
                "list_company_jobs",
                1,
                items="max_results",
                only_on_result=True,
                person_lookup=False,
            ),
            CreditAction("enrich_person", 1, only_on_result=True),
            CreditAction("find_work_email", 1, only_on_result=True),
            CreditAction("find_phone", 1, only_on_result=True),
            CreditAction("email_to_person", 1, only_on_result=True),
            CreditAction("phone_to_person", 1, only_on_result=True),
            CreditAction("enrich_company", 1, only_on_result=True, person_lookup=False),
            CreditAction("domain_to_linkedin", 1, only_on_result=True, person_lookup=False),
            CreditAction("linkedin_to_domain", 1, only_on_result=True, person_lookup=False),
            CreditAction("company_employee_countries", 1, only_on_result=True, person_lookup=False),
            CreditAction(
                "company_employee_departments", 1, only_on_result=True, person_lookup=False
            ),
        ),
        balance=BalanceRead("get_key_info", credits_left="records_remaining"),
        caps=(
            Cap("find_decision_maker", "max_results", 50),
            Cap("find_employees", "max_results", 50),
            Cap("search_people", "max_results", 50),
            Cap("search_companies", "max_results", 50),
            Cap("find_hiring_companies", "max_results", 50),
            Cap("find_companies_by_people", "max_results", 50),
            Cap("search_jobs", "max_results", 50),
            Cap("list_company_jobs", "max_results", 50),
        ),
    ),
    App(
        id="fullenrich",
        name="FullEnrich",
        what="Finds work and personal emails and mobiles",
        shelf="find_people",
        # FullEnrich's MCP server answers at most 10 results after charging for more.
        route=ApiRoute("https://app.fullenrich.com/api/v2", hosts=("app.fullenrich.com",)),
        connects_by="key",
        reads="people's and companies' profiles, your enrichments and reverse lookups, and your"
        " credits",
        may_change="Finding work and personal emails and mobiles, reverse email lookups and people"
        " and company searches, which spend your credits only on your yes",
        # A key says nothing of whose it is: FullEnrich keeps one connection.
        who_signed_in=None,
        key_help=KeyHelp(
            words="In FullEnrich, open API from the menu, then copy your API key and paste it"
            " here.",
            link="https://app.fullenrich.com/app/api",
        ),
        # Reading the credits the key can spend, which costs nothing.
        key_check=KeyCheck("getAccountCredits"),
        switched_off=(
            "FullEnrich's terms ask for a specific agreement before its API is built into software"
            " others use, and its Terms (5, 6.1) keep its use internal and unresold (old Atlas's"
            " terms review, 2026-09-29)."
        ),
        free=(
            "getAccountCredits",
            "GetContactBulkEnrichByID",
            "GetContactBulkReverseEmailByID",
        ),
        credits=(
            CreditAction(
                "postContactBulkEnrich",
                1,
                items="data",
                only_on_result=True,
                asked_for=_FULLENRICH_FIELDS,
            ),
            CreditAction("postContactBulkReverseEmail", 1, items="data", only_on_result=True),
            CreditAction(
                "postPeopleSearch", 0.25, items="limit", only_on_result=True, person_lookup=False
            ),
            CreditAction(
                "postCompanySearch", 0.25, items="limit", only_on_result=True, person_lookup=False
            ),
            CreditAction("postPeopleLookup", 0.25, only_on_result=True),
            CreditAction("postCompanyLookup", 0.25, only_on_result=True, person_lookup=False),
        ),
        balance=BalanceRead("getAccountCredits", credits_left="balance"),
        # A FullEnrich search has returned 10,000 paid rows, so each is held to 100.
        caps=(Cap("postPeopleSearch", "limit", 100), Cap("postCompanySearch", "limit", 100)),
    ),
    App(
        id="zerobounce",
        name="ZeroBounce",
        what="Checks addresses, on your credits",
        shelf="find_people",
        # Of ZeroBounce's three hosts Atlas uses the default, api.zerobounce.net, which checks
        # within the EU; api-us asks the caller's consent to US processing.
        route=ApiRoute(
            "https://api.zerobounce.net/v2", hosts=("api.zerobounce.net",), auth="api_key"
        ),
        connects_by="key",
        reads="whether email addresses are deliverable, when inboxes were last active, email"
        " scores, your allow and block rules, your API use and your credits",
        may_change="Email checks, scores and email finds, which spend your credits only on your"
        " yes",
        # A key says nothing of whose it is: ZeroBounce keeps one connection.
        who_signed_in=None,
        key_help=KeyHelp(
            words="In ZeroBounce, open API from the menu, then API Keys. Copy a key and paste it"
            " here.",
            link="https://www.zerobounce.net/members/apikey",
        ),
        # ZeroBounce answers a key it doesn't know with -1 credits rather than an error.
        key_check=KeyCheck("getCredits", refused_when_negative="Credits"),
        switched_off=(
            "ZeroBounce's Terms (2) let no customer make the service available to any third"
            " party; integrations go through its Integration Partner form (old Atlas's terms"
            " review, 2026-09-29)."
        ),
        free=("getCredits", "getApiUsage", "listFilters"),
        # Its Warmup API sends email from the user's mailboxes, with a key of its own.
        never_words=("warmup",),
        credits=(
            CreditAction("validate", 1, only_on_result=True),
            CreditAction("validateBatch", 1, items="email_batch", only_on_result=True),
            CreditAction("guessFormat", 20, only_on_result=True),
            CreditAction("getActivity", 1, only_on_result=True),
            CreditAction("getScore", 1),
        ),
        balance=BalanceRead("getCredits", credits_left="Credits"),
    ),
)
