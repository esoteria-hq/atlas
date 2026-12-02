"""The people and email finders and checkers of the apps table (`atlas.apps`) reached through their
own APIs, on the Connectors page's Find people shelf after those reached through their MCP servers
(`apps_find_people`), in the order it lists them: Tomba, Icypeas, and FullEnrich and ZeroBounce,
switched off."""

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

# Tomba's balances (docs.tomba.io/usage-and-quotas, 2026-10-12), each its allowance less its use
# in its account read: search credits (finders, enrichment, phones, company search), verification
# credits (its verifier) and email count credits (email count, format and location).
_TOMBA_SEARCHES = BalanceRead(
    "Account", credits_left="requests.domains.available", used="requests.domains.used"
)
_TOMBA_VERIFICATIONS = BalanceRead(
    "Account", credits_left="requests.verifications.available", used="requests.verifications.used"
)
_TOMBA_COUNTS = BalanceRead(
    "Account", credits_left="requests.count.available", used="requests.count.used"
)
# A phone with an address costs Tomba's 5 credits more.
_TOMBA_PHONE = {"enrich_mobile": 6.0}

# What FullEnrich charges for each thing an enrichment's contact asks for, when it finds it
# (docs.fullenrich.com/api/v2/general/credit, 2026-10-12).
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
        # Tomba's API (docs.tomba.io, 2026-10-12): an app acting for another Tomba user signs in
        # with OAuth 2.0 at api.tomba.io, registering itself (PKCE, dynamic registration);
        # access lasts 15 minutes, a refresh token 30 days. Atlas asks every scope but `account`
        # (Tomba's settings and API keys). Its account read holds the account's API secret and a
        # support chat token, never passed on.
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
        # Free per Tomba's Credits and usage page: the account and management reads (its usage
        # and logs take no OAuth token, so its catalogue leaves them out), domain status and
        # suggestions, technologies (it asks only that search credits are left), and bulk jobs'
        # reads.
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
        # Leads, lists and their attributes, and bulk jobs, whose credits are spent only when
        # their results are first downloaded.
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
        # Its API keys and the bulk webhook secret; deleting, archiving or cancelling anything;
        # and flagging data, which reaches Tomba's people.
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
        # Charged only on a result, as each says (docs.tomba.io/usage-and-quotas, 2026-10-12): a
        # finder 1 search credit, 6 with a phone; a domain search 1 for each 10 (or part of 10)
        # results asked, and 5 more for each address with a phone; a verifier 1 verification
        # credit; a phone 5; a company search 1; similar companies 1 for each 10 asked;
        # Clearbit-style person and company 1, both 2; a phone check 1 whatever it finds; an
        # email count, format or location 1 email count credit each call.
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
        # A domain search or similar companies asks 10 at most, Tomba's own default: more pages
        # cost more credits each.
        caps=(Cap("DomainSearch", "limit", 10), Cap("Similar", "limit", 10)),
    ),
    App(
        id="icypeas",
        name="Icypeas",
        what="Finds work emails and profiles",
        shelf="find_people",
        # Icypeas's API (api-doc.icypeas.com, 2026-10-12): the key alone is the `Authorization`
        # header. Its subscription read holds Stripe's ids and links, never passed on.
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
        # Reading the rep's latest search, which costs nothing.
        key_check=KeyCheck("readSearches", arguments={"mode": "single", "limit": 1}),
        # Free per its Credit cost page: reading searches, counting a search's matches, and the
        # rep's subscription and credits (which asks their Icypeas login email, so it is no
        # balance read: a cost card shows no balance).
        free=(
            *("readSearches", "readBulkSearches", "countPeople", "countCompanies"),
            "subscriptionInformation",
        ),
        # Its Credit cost page (api-doc.icypeas.com/how-works/credit-cost, 2026-10-12): an email
        # search 1 for each email found, a domain search 1 if it finds any, a check 0.1; a person
        # or company from the database 0.02 each returned; a reverse lookup 10 if found; a
        # profile 1.5 and a company page 0.5 if found; a profile URL 1 if found. A bulk search's
        # row costs what its single search does, its most 1; many profiles at once a person's 1.5
        # each at most.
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
        # A people or company search returns 100 a page unless asked for up to 200; old Atlas
        # found one returning 50,000 paid rows, so each is held to 100.
        caps=(
            Cap("findPeople", "pagination.size", 100),
            Cap("findCompanies", "pagination.size", 100),
        ),
    ),
    App(
        id="fullenrich",
        name="FullEnrich",
        what="Finds work and personal emails and mobiles",
        shelf="find_people",
        # FullEnrich's API v2 (docs.fullenrich.com, 2026-10-12): the key as a Bearer token. Its MCP
        # server answers at most 10 results after charging for more, so Atlas uses its API.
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
        # Reading the credits the key can spend, which costs nothing. (Its own key check,
        # `checkKey`, is never offered: its name says it touches keys.)
        key_check=KeyCheck("getAccountCredits"),
        switched_off=(
            "FullEnrich's terms ask for a specific agreement before its API is built into software"
            " others use, and its Terms (5, 6.1) keep its use internal and unresold (old Atlas's"
            " terms review, 2026-09-29)."
        ),
        # Its credits, and the results of an enrichment or reverse lookup started, polled until
        # FINISHED: reading them costs nothing.
        free=(
            "getAccountCredits",
            "GetContactBulkEnrichByID",
            "GetContactBulkReverseEmailByID",
        ),
        # Its Credits page (docs.fullenrich.com/api/v2/general/credit, 2026-10-12), each charged
        # only on a result: an enrichment's contact by what it asks for (a work email 1, a
        # personal email 3, a mobile 10), spent as the job finds them; a reverse lookup 1 for
        # each email whose person it finds; a search 0.25 for each person or company it returns
        # (one exported before costs nothing again), a lookup the same for the one it finds.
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
        # Its description says a search returns 10 unless asked for up to 100; old Atlas found
        # one returning 10,000 paid rows, so each is held to 100.
        caps=(Cap("postPeopleSearch", "limit", 100), Cap("postCompanySearch", "limit", 100)),
    ),
    App(
        id="zerobounce",
        name="ZeroBounce",
        what="Checks addresses, on your credits",
        shelf="find_people",
        # ZeroBounce's API v2 (zerobounce.net/docs, 2026-10-12): the key as the `api_key` query
        # parameter (its batch check takes it in its body). Of its three hosts Atlas uses the
        # default, api.zerobounce.net, which its API Endpoints page says checks within the EU;
        # api-us keeps checks in the US, each of its pages asking the caller's consent to US
        # processing, and api-eu is the default's twin. No rep is asked to pick: one host keeps
        # the route one place, and the EU's is the stricter privacy home for addresses.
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
        # Reading the credits left, which costs nothing. ZeroBounce answers a key it doesn't know
        # with -1 credits rather than an error.
        key_check=KeyCheck("getCredits", refused_when_negative="Credits"),
        switched_off=(
            "ZeroBounce's Terms (2) let no customer make the service available to any third"
            " party; integrations go through its Integration Partner form (old Atlas's terms"
            " review, 2026-09-29)."
        ),
        # Its credits, the key's own API use (the usage read takes no key but the rep's: Atlas
        # sends no other) and the allow and block rules cost nothing.
        free=("getCredits", "getApiUsage", "listFilters"),
        # Its Warmup API sends email from the rep's mailboxes, with a key of its own: never
        # offered, whatever a method doing it is called.
        never_words=("warmup",),
        # Its pages (2026-10-12): a check 1 credit, none for an unknown result, a batch 1 an
        # address; an email find or domain search 20 when it finds one; activity data a credit
        # when it finds activity; an A.I. score 1 an address.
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
