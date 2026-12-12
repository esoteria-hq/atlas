"""Operations, HR, agreement and social publishing connectors: Okta, Gusto, DocuSign, X and
LinkedIn publishing."""

from atlas.apps_entry import (
    ApiRoute,
    App,
    AppSetting,
    Cap,
    EsoteriasApp,
    KeyCheck,
    KeyHelp,
    McpRoute,
    WhoSignedIn,
)

LAUNCH_CONNECTOR_APPS: tuple[App, ...] = (
    App(
        id="okta",
        name="Okta",
        what="Users, last logins and assigned apps for seat audits",
        shelf="automation",
        route=ApiRoute(
            "https://tenant.okta.com/api/v1",
            hosts=(),
            auth="ssws",
            tenant_setting="domain",
            response_bytes=2 * 1024 * 1024,
            withheld=("credentials", "password", "recovery_question"),
        ),
        connects_by="key",
        reads=(
            "your organization's Okta users, last login timestamps, assigned apps and system logs"
        ),
        may_change=None,
        who_signed_in=None,
        key_help=KeyHelp(
            words=(
                "In the Okta Admin Console, open Security, then API, then Tokens, and create a"
                " read-only API token. Paste the token and your Okta org URL here."
            ),
            link="https://developer.okta.com/docs/guides/create-an-api-token/",
        ),
        settings=(
            AppSetting(
                "domain",
                "Okta org URL",
                "Exact org origin, for example https://acme.okta.com."
                " Custom domains are not supported.",
                "text",
                "with_key",
                identity=True,
            ),
        ),
        key_check=KeyCheck("get_current_user", account=("id",)),
        free=(
            "get_current_user",
            "list_users",
            "get_user",
            "list_apps",
            "list_app_users",
            "list_logs",
        ),
        caps=(
            Cap("list_users", "limit", 200),
            Cap("list_apps", "limit", 200),
            Cap("list_app_users", "limit", 200),
            Cap("list_logs", "limit", 100),
        ),
        only_listed=True,
    ),
    App(
        id="gusto",
        name="Gusto",
        what="Payroll, employees, contractors and benefits",
        shelf="automation",
        route=McpRoute("https://mcp.api.gusto.com/"),
        connects_by="sign_in",
        reads=(
            "your employees, contractors, departments, compensation, benefits and payroll history"
        ),
        may_change="Employee, contractor and payroll updates you ask for, only on your yes",
        who_signed_in=None,
    ),
    App(
        id="docusign",
        name="DocuSign",
        what="Agreements, envelopes, templates and contract PDFs",
        shelf="docs",
        route=McpRoute(
            "https://mcp.docusign.com/mcp",
            scopes=("signature", "search_read", "adm_store_unified_repo_read"),
            client=("ATLAS_DOCUSIGN_CLIENT_ID", "ATLAS_DOCUSIGN_CLIENT_SECRET"),
        ),
        connects_by="sign_in",
        reads="your DocuSign envelopes, recipient statuses, templates and agreements",
        may_change=(
            "Envelopes and signature requests you ask Atlas to draft or send, only on your yes"
        ),
        who_signed_in=None,
    ),
    App(
        id="x",
        name="X",
        what="Posts, timelines, mentions, lists, bookmarks and X Chat",
        shelf="automation",
        route=McpRoute(
            "https://api.x.com/mcp",
            scopes=(
                *("tweet.read", "tweet.write", "users.read", "follows.read"),
                *("space.read", "mute.read", "like.read", "list.read", "list.write"),
                *("block.read", "block.write", "bookmark.read", "bookmark.write"),
                *("dm.read", "dm.write", "media", "offline.access"),
            ),
            client=("ATLAS_X_CLIENT_ID",),
        ),
        connects_by="sign_in",
        reads=(
            "your X profile, timeline, posts, mentions, search results, lists, bookmarks,"
            " Spaces and X Chat"
        ),
        may_change="Posts, replies, media uploads, lists, bookmarks and messages you approve",
        who_signed_in=None,
    ),
    App(
        id="linkedin_publish",
        name="LinkedIn Publishing",
        what="Posts and PDF document carousels on LinkedIn",
        shelf="outreach",
        route=ApiRoute(
            "https://api.linkedin.com",
            hosts=("api.linkedin.com",),
            headers={
                "LinkedIn-Version": "202601",
                "X-Restli-Protocol-Version": "2.0.0",
            },
            sign_in=EsoteriasApp(
                "https://www.linkedin.com/oauth/v2/authorization",
                "https://www.linkedin.com/oauth/v2/accessToken",
                ("openid", "profile", "email", "w_member_social"),
                ("ATLAS_LINKEDIN_CLIENT_ID", "ATLAS_LINKEDIN_CLIENT_SECRET"),
            ),
        ),
        connects_by="sign_in",
        reads="your LinkedIn profile identity and member organizations",
        may_change="LinkedIn posts and PDF document carousels you approve before publishing",
        who_signed_in=WhoSignedIn("get_me", account=("sub",), address="email", name=("name",)),
        free=("get_me", "list_organizations"),
        changes=("create_post", "initialize_document_upload"),
        seen_by_others=("create_post",),
        only_listed=True,
    ),
)
