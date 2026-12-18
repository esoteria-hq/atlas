"""Every /ws method that changes something carries a request key, so a repeat never runs twice
(docs/adr/2026-11-09-one-request-key-per-user-intent.md)."""

from atlas.api.contracts.request_keys import Keyed
from atlas.api.ws import METHODS

READS = frozenset(
    {
        "approval.card_file",
        "approval.card_file_picture",
        "approval.card_file_sheets",
        "approval.card_file_text",
        "approval.decision_status",
        "approval.list",
        "approval.original",
        "approval.picture",
        "approval.send_rule",
        "approval.thread",
        "artifact.get",
        "artifact.list",
        "artifact.preview",
        "artifact.read",
        "artifact.sheets",
        "artifact.text",
        "audio.get",
        "audio.test_key",
        "auto_review.numbers",
        "auto_review.read",
        "brief.settings",
        "calendar.free_busy",
        "calendar.list",
        "campaign.get",
        "campaign.list",
        "can.list",
        "canvas.diff",
        "canvas.get",
        "canvas.image",
        "canvas.refresh",
        "canvas.versions",
        "cart.list",
        "code_git.diff",
        "code_git.repos",
        "code_git.status",
        "code_git.worktrees",
        "code_session.get",
        "code_session.list",
        "coding_harness.read",
        "coding_job.diff",
        "coding_job.list",
        "coding_job.open_folder",
        "coding_job.work",
        "commerce.list",
        "compose.app_act",
        "computer.presence",
        "connect_card.list",
        "connection.list",
        "connector.list",
        "cost.read",
        "decision.get",
        "discovery.status",
        "doc.diff",
        "doc.get",
        "doc.versions",
        "document.get",
        "document.list",
        "embeddings.get",
        "execution.get",
        "execution.list",
        "files_reach.get",
        "financial.summary",
        "finance.picture",
        "github.repositories",
        "image.get",
        "image.test_key",
        "video.get",
        "video.test_key",
        "links.titles",
        "mac_app_grants.list",
        "mac_execution.list",
        "mac_file.read",
        "mcp.catalog",
        "mcp.list",
        "mcp.status",
        "mcp_app.list",
        "meeting.get",
        "meeting.history",
        "memory.files",
        "memory.markers",
        "memory.overview",
        "message_file.picture",
        "message_file.read",
        "message_file.received",
        "message_file.sheets",
        "message_file.text",
        "model.health",
        "browser.health",
        "onepassword.list_requests",
        "onepassword.status",
        "open_item.list",
        "open_item.search",
        "page.history",
        "page.suggest",
        "passkey.begin",
        "permission_levels.read",
        "ping",
        "playbook.inspect",
        "playbook.list",
        "playbook.status",
        "prompt.status",
        "prospect_list.list",
        "prospect_list.rows",
        "rep.export",
        "rep.get",
        "references.list",
        "references.read",
        "request.status",
        "research.feed_list",
        "research.sources",
        "rolodex.history",
        "rolodex.linkedin_file",
        "rolodex.page",
        "safety.read",
        "rolodex.pages",
        "rolodex.source",
        "routine.cards",
        "network.ca_list",
        "network.tailscale_state",
        "routine.list",
        "routine.preflight",
        "routine.read",
        "routine.resilience_status",
        "routine.run_words",
        "routine.suggestions",
        "routine.templates",
        "routine.upcoming",
        "saved_login.list",
        "screen.endings",
        "screen.open",
        "screen.state",
        "memory.import_preview",
        "model_key.get",
        "model_key.local_servers",
        "model_key.models",
        "model_key.programs",
        "model_key.test",
        "model_setup_card.list",
        "secret.list",
        "secret_request.list",
        "secure_form.list",
        "session.events.since",
        "session.history",
        "session.list",
        "session.marks",
        "session.resume",
        "session.search",
        "share.list",
        "skill.list",
        "skill.read",
        "source.list",
        "speech.get",
        "starters.today",
        "sync.state",
        "task.answered",
        "task.list",
        "task.questions",
        "task.todos",
        "teaching.get",
        "teaching.list",
        "text_sends.read",
        "bringing.read",
        "trail.dismissed",
        "trail.list",
        "transcript.download",
        "vault.export_backup",
        "vault.list",
        "vault.status",
        "vault.totp_code",
        "voice_memo.audio",
        "voice_memo.segments",
        "web_search.get",
        "webhook.history",
        "webhook.list",
        "worth.tally",
    }
)

LEASES = frozenset({"notification.claim"})

OWN_KEYS = {
    "prompt.submit": "client_message_id",
    "approval.decide": "decision_id",
    "approval.decide_all": "decision_id",
    "calendar.create": "request_id",
    "recording.register": "recording_id",
}


def test_every_method_that_changes_something_carries_a_request_key() -> None:
    unkeyed = [
        f"{name}: {contract.params.__name__}"
        for name, contract in sorted(METHODS.items())
        if name not in READS | LEASES
        and name not in OWN_KEYS
        and not issubclass(contract.params, Keyed)
    ]

    assert unkeyed == [], (
        "These methods change something but their params carry no request key, so a repeat (a "
        "second press, a dropped connection, a restart) can run them twice. Make each params "
        "model extend `Keyed` (atlas/api/contracts/request_keys.py) and call the method with "
        "`engine.once` on the desktop; if the method only reads, add it to READS here, or to "
        "LEASES if it only leases what it answers: " + ", ".join(unkeyed)
    )


def test_a_read_carries_no_request_key_and_an_own_key_is_a_field() -> None:
    keyed_reads = [name for name in READS | LEASES if issubclass(METHODS[name].params, Keyed)]
    missing = [
        name for name, field in OWN_KEYS.items() if field not in METHODS[name].params.model_fields
    ]

    assert keyed_reads == [], f"Reads that carry a request key, so look like changes: {keyed_reads}"
    assert missing == [], f"Methods whose own key isn't one of their params: {missing}"
    assert set(READS) | LEASES | set(OWN_KEYS) <= set(METHODS)
