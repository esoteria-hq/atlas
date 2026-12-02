"""The file, deck and board apps of the apps table (`atlas.apps`), on the Connectors page's
Documents shelf after Atlas's own Figma and Notion, in the order it lists them: each reached
through the vendor's own MCP server (`.scratch/vendor-mcp-apps/spec.md`; each server's live
metadata and tools, `.scratch/vendor-mcp-apps/research/`, 2026-10-15)."""

from atlas.apps_entry import App, CreditAction, McpRoute

# Gamma publishes a range, not one figure: a card costs 1 to 3 credits and an image 2 to 125.
_GAMMA_CREDITS = "1 to 3 Gamma credits a card, and 2 to 125 an image"
# Canva names only `generate-design`; its other AI tools spend credits on some plans.
_CANVA_CREDITS = "Canva AI credits, as your plan counts them"

DOCS_APPS: tuple[App, ...] = (
    App(
        id="dropbox",
        name="Dropbox",
        what="Your files and folders",
        shelf="docs",
        # Its own scopes for files, folders and links; never its team, admin or permanent delete.
        # Its server registers only the clients it trusts, so Atlas signs in as Esoteria's app in
        # Dropbox's App Console (registered 2026-10-20, development status: 500 reps at most,
        # production review past 50), asking to stay signed in, as its short tokens refresh only
        # then; its revocation is an RPC taking the access token.
        route=McpRoute(
            "https://mcp.dropbox.com/mcp",
            scopes=(
                *("account_info.read", "files.metadata.read", "files.metadata.write"),
                *("files.content.read", "files.content.write", "sharing.read"),
                "file_requests.read",
            ),
            client=("ATLAS_DROPBOX_CLIENT_ID", "ATLAS_DROPBOX_CLIENT_SECRET"),
            consent_asks=(("token_access_type", "offline"),),
            revokes_by_bearer=True,
        ),
        connects_by="sign_in",
        reads="your files and folders: their text, transcripts and versions",
        may_change="Files and folders you ask Atlas to create, copy or move",
        # `WhoAmI`'s fields aren't published.
        who_signed_in=None,
        free=(
            *("ListFolder", "GetFileMetadata", "GetFileContent", "Search", "WhoAmI"),
            *("CheckJobStatus", "ListSharedLinks", "GetSharedLinkMetadata", "GetFileRequest"),
            *("ListFileRequests", "ListFileRevisions", "ListRestoreEvents", "GetTranscript"),
            *("GetMarkdown", "DownloadLink"),
        ),
        # Sharing a link by email and asking anyone for files, rewinding a whole folder, and the
        # team's usage.
        never=("CreateSharedLink", "CreateFileRequest", "RestoreFolder", "GetUsageAndQuota"),
    ),
    App(
        id="gamma",
        name="Gamma",
        what="Decks, docs and pages made with AI",
        shelf="docs",
        # Gamma's `generate` scope is the one that makes and edits; its metadata names its host as
        # the resource.
        route=McpRoute("https://mcp.gamma.app/mcp", scopes=("generate",)),
        connects_by="sign_in",
        reads="your gammas, themes, folders, comments and who viewed them",
        may_change="Decks and pages you ask Atlas to make or edit, on your Gamma credits",
        # Gamma has no read of who signed in.
        who_signed_in=None,
        free=(
            *("get_gammas", "search_gammas", "search_templates", "read_gamma", "get_themes"),
            *("get_folders", "get_gamma_comments", "get_gamma_analytics"),
            *("get_gamma_card_analytics", "get_gamma_viewer_analytics"),
            *("get_gamma_viewer_detail_analytics", "get_generation_status"),
            *("get_image_generation_status", "get_export_status", "get_edit_status"),
        ),
        credits=(
            CreditAction("generate", None, in_words=_GAMMA_CREDITS),
            CreditAction("generate_multi_page_gamma", None, in_words=_GAMMA_CREDITS),
            CreditAction("generate_from_template", None, in_words=_GAMMA_CREDITS),
            CreditAction("generate_image", None, in_words=_GAMMA_CREDITS),
            CreditAction("edit_gamma", None, in_words="Gamma credits for the work the edit does"),
            CreditAction("export_gamma", None, in_words="Gamma credits, where your plan charges"),
        ),
        # Its generations' `sharingOptions` email the deck to whoever they name and set who else
        # may see or edit it.
        never_arguments=("sharingOptions",),
    ),
    App(
        id="canva",
        name="Canva",
        what="Designs, presentations and brand templates",
        shelf="docs",
        # Canva's address for clients made in its Developer Portal, whose sign-in server
        # (www.canva.com) registers none: Atlas signs in as the app Esoteria made there
        # (2026-10-20), which must have each of these scopes set.
        route=McpRoute(
            "https://api.canva.com/connect/v1/mcp",
            client=("ATLAS_CANVA_CLIENT_ID", "ATLAS_CANVA_CLIENT_SECRET"),
            scopes=(
                *("profile:read", "design:meta:read", "design:content:write"),
                *("design:content:read", "folder:read", "folder:write"),
                *("brandtemplate:content:read", "brandtemplate:meta:read", "comment:write"),
                *("comment:read", "asset:read", "asset:write", "brandkit:read"),
                "help:answers:read",
            ),
        ),
        connects_by="sign_in",
        reads="your designs, folders, brand templates and comments",
        may_change="Designs you ask Atlas to make or edit, on your Canva AI credits",
        who_signed_in=None,
        reached_when_asked=True,
        free=(
            *("search-designs", "read-design", "get-assets", "get-export-formats"),
            *("list-comments", "list-replies", "list-folder-items", "search-folders"),
            *("search-brand-templates", "list-brand-kits", "get-brand-template-dataset"),
            *("get-design-dataset", "resolve-shortlink", "help", "get-create-design-async-job"),
            *("get-generate-image-job", "get-separate-image-layers-job"),
        ),
        credits=(
            CreditAction("generate-design", None, in_words=_CANVA_CREDITS),
            CreditAction("create-design", None, in_words=_CANVA_CREDITS),
            CreditAction("generate-design-structured", None, in_words=_CANVA_CREDITS),
            CreditAction("generate-image", None, in_words=_CANVA_CREDITS),
            CreditAction("remove-background", None, in_words=_CANVA_CREDITS),
            CreditAction("separate-image-layers", None, in_words=_CANVA_CREDITS),
            CreditAction("resize-design", None, in_words=_CANVA_CREDITS),
        ),
        # Publishing a template to the whole organization, and the draft that only leads to it.
        never=("publish-brand-template", "create-brand-template-draft"),
    ),
    App(
        id="miro",
        name="Miro",
        what="Boards, diagrams and prototypes",
        shelf="docs",
        # Miro's server is at its host's root, named with a closing slash.
        route=McpRoute("https://mcp.miro.com/", scopes=("boards:read", "boards:write")),
        connects_by="sign_in",
        reads=(
            "the boards of the Miro team you pick: their items, comments, tables and prototypes"
            " (each call counts toward Miro's daily limit for your plan)"
        ),
        may_change="Boards and items you ask for",
        # Miro has no read of who signed in.
        who_signed_in=None,
        free=(
            *("board_search_boards", "canvas_search", "canvas_read_as_svg"),
            *("canvas_get_canvas_composer_skill", "canvas_load_format_skill"),
            *("comment_list_comments", "image_get_data", "image_get_url", "table_list_rows"),
            "prototype_read",
        ),
    ),
)
