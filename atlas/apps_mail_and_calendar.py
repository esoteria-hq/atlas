"""The scheduling and meeting apps of the apps table (`atlas.apps`), on the Connectors page's Mail
and calendar shelf after Atlas's own Google and Microsoft, in the order it lists them: each
reached through the vendor's own MCP server (`.scratch/vendor-mcp-apps/spec.md`; each server's
live metadata and tools, `.scratch/vendor-mcp-apps/research/`, 2026-10-15)."""

from atlas.apps_entry import App, McpRoute

MAIL_AND_CALENDAR_APPS: tuple[App, ...] = (
    App(
        id="calendly",
        name="Calendly",
        what="Your booking links and booked meetings",
        shelf="mail_and_calendar",
        # Calendly's server is at its host's root, which its metadata names with a closing slash;
        # its scopes are its own to attach, so none is asked.
        route=McpRoute("https://mcp.calendly.com"),
        connects_by="sign_in",
        reads="your event types, booked meetings and who booked them, and your availability",
        may_change="Booking links, event types and meetings you ask for",
        # `users-get_current_user`'s answer through the MCP server isn't published: one connection
        # until a live answer.
        who_signed_in=None,
        free=(
            *("event_types-list_event_types", "event_types-get_event_type"),
            "event_types-list_event_type_available_times",
            "event_types-list_event_type_availability_schedule",
            *("locations-list_user_meeting_locations", "meetings-list_events"),
            *("meetings-get_event", "meetings-list_event_invitees", "meetings-get_event_invitee"),
            *("meetings-get_invitee_no_show", "availability-list_user_availability_schedules"),
            *("availability-get_user_availability_schedule", "availability-list_user_busy_times"),
            *("routing_forms-list_routing_forms", "routing_forms-get_routing_form"),
            "routing_forms-list_routing_form_submissions",
            "routing_forms-get_routing_form_submission",
            *("users-get_current_user", "users-get_user", "organizations-get_organization"),
        ),
        # Cancelling a meeting with someone, deleting a no-show, the organization's members and
        # invitations, and the vendor's own skill loaders.
        never=(
            *("meetings-cancel_event", "meetings-delete_invitee_no_show"),
            "organizations-list_organization_memberships",
            "organizations-get_organization_membership",
            "organizations-list_organization_invitations",
            "organizations-create_organization_invitation",
            "organizations-revoke_organization_invitation",
            *("list_calendly_skills", "load_calendly_skill"),
        ),
    ),
    App(
        id="fireflies",
        name="Fireflies",
        what="Call transcripts, summaries and action items",
        shelf="mail_and_calendar",
        route=McpRoute("https://api.fireflies.ai/mcp", scopes=("profile", "email")),
        connects_by="sign_in",
        reads="your meetings' transcripts, summaries and action items, and their soundbites",
        may_change="Meeting titles and channels you ask for",
        # `fireflies_get_user`'s fields through the MCP server aren't published.
        who_signed_in=None,
        switched_off=(
            "Fireflies' terms (2026-09-28, §6(a)) forbid software that interacts with Fireflies"
            " without its prior written consent."
        ),
        free=(
            *("fireflies_search", "fireflies_get_transcripts", "fireflies_get_transcript"),
            *("fireflies_fetch", "fireflies_get_summary", "fireflies_get_active_meetings"),
            *("fireflies_get_analytics", "fireflies_list_channels", "fireflies_get_channel"),
            *("fireflies_get_soundbites", "fireflies_get_user", "fireflies_get_user_contacts"),
        ),
        # Sharing a transcript with anyone by email, a soundbite that may be public, taking
        # someone's access away, the team's members, and the Enterprise rules' runs.
        never=(
            *("fireflies_share_meeting", "fireflies_create_soundbite"),
            "fireflies_revoke_meeting_access",
            *("fireflies_get_usergroups", "fireflies_get_rule_executions"),
        ),
    ),
)
