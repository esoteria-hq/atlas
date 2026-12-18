"""Workplace suite connectors: Box, Zoom, and Workday."""

from atlas.apps_entry import ApiRoute, App, AppSetting, Cap, KeyCheck, KeyHelp

BOX_APP: App = App(
    id="box",
    name="Box",
    what="Cloud files, folders, comments and shared links",
    shelf="docs",
    route=ApiRoute(
        base="https://api.box.com/2.0",
        hosts=("api.box.com",),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=("access_token", "token", "authorization"),
    ),
    connects_by="key",
    reads=(
        "your Box account profile, folder listings, file and folder metadata, content search"
        " results, and file comments"
    ),
    may_change=(
        "Creating folders, posting file comments, and creating shared links, only on your"
        " explicit approval"
    ),
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In the Box Developer Console, open your app's Configuration tab, generate a"
            " Developer Token or OAuth 2.0 Bearer access token with the scopes you need, and"
            " paste it here."
        ),
        link="https://developer.box.com/guides/authentication/tokens/developer-tokens/",
    ),
    key_check=KeyCheck("get_current_user", account=("id",)),
    free=(
        "get_current_user",
        "list_folder_items",
        "get_file",
        "get_folder",
        "search_content",
        "list_file_comments",
    ),
    changes=(
        "create_folder",
        "create_comment",
        "create_shared_link",
    ),
    seen_by_others=(
        "create_folder",
        "create_comment",
        "create_shared_link",
    ),
    caps=(
        Cap("list_folder_items", "limit", 100),
        Cap("search_content", "limit", 100),
        Cap("list_file_comments", "limit", 100),
    ),
    only_listed=True,
)

ZOOM_APP: App = App(
    id="zoom",
    name="Zoom",
    what="Meetings, cloud recordings, summaries and attendance",
    shelf="mail_and_calendar",
    route=ApiRoute(
        base="https://api.zoom.us/v2",
        hosts=("api.zoom.us",),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=(
            "access_token",
            "token",
            "authorization",
            "start_url",
            "password",
            "encrypted_password",
        ),
    ),
    connects_by="key",
    reads=(
        "your Zoom account profile, scheduled and past meetings, cloud recordings, AI meeting"
        " summaries, and past meeting participants"
    ),
    may_change="Creating and updating Zoom meetings, only on your explicit approval",
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In the Zoom App Marketplace, create a Server-to-Server OAuth or OAuth app with the"
            " user, meeting, and cloud recording scopes you need, generate a Bearer access token,"
            " and paste it here."
        ),
        link="https://developers.zoom.us/docs/api/",
    ),
    key_check=KeyCheck("get_current_user", account=("id",)),
    never=("delete_meeting",),
    free=(
        "get_current_user",
        "list_meetings",
        "get_meeting",
        "list_recordings",
        "get_meeting_summary",
        "list_past_participants",
    ),
    changes=(
        "create_meeting",
        "update_meeting",
    ),
    seen_by_others=(
        "create_meeting",
        "update_meeting",
    ),
    caps=(
        Cap("list_meetings", "page_size", 100),
        Cap("list_recordings", "page_size", 100),
        Cap("list_past_participants", "page_size", 100),
    ),
    only_listed=True,
)

WORKDAY_APP: App = App(
    id="workday",
    name="Workday",
    what="Read-only workers, time off, orgs and requisitions",
    shelf="automation",
    route=ApiRoute(
        base="https://workday.com",
        hosts=("workday.com", "myworkday.com"),
        auth="bearer",
        response_bytes=2 * 1024 * 1024,
        withheld=(
            "access_token",
            "refresh_token",
            "token",
            "authorization",
            "ssn",
            "national_id",
        ),
    ),
    connects_by="key",
    reads=(
        "your current Workday worker profile, worker directory, time-off entries, organizations,"
        " and job requisitions"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        words=(
            "In Workday, register an API client with read-only scopes for Common, Staffing,"
            " Absence Management, and Recruiting, obtain a Bearer access token, and paste it"
            " alongside your Workday API host and tenant slug."
        ),
        link="https://community.workday.com/sites/default/files/file-hosting/restapi/index.html",
    ),
    settings=(
        AppSetting(
            "host",
            "Workday API host",
            "Your tenant's Workday host, for example wd2-impl-services1.workday.com or"
            " wd5-services1.myworkday.com.",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "tenant",
            "Workday tenant",
            "Your Workday tenant slug (letters, digits, underscores, hyphens).",
            "text",
            "with_key",
            identity=True,
        ),
    ),
    key_check=KeyCheck("get_current_worker", account=("id",)),
    free=(
        "get_current_worker",
        "list_workers",
        "get_worker",
        "list_time_off_entries",
        "list_organizations",
        "list_job_requisitions",
    ),
    changes=(),
    caps=(
        Cap("list_workers", "limit", 100),
        Cap("list_time_off_entries", "limit", 100),
        Cap("list_organizations", "limit", 100),
        Cap("list_job_requisitions", "limit", 100),
    ),
    only_listed=True,
)

WORKPLACE_CONNECTOR_APPS: tuple[App, ...] = (
    BOX_APP,
    ZOOM_APP,
    WORKDAY_APP,
)
