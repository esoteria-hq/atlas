"""Every /ws method that changes something carries a request key, so a repeat never runs twice
(docs/adr/2026-11-09-one-request-key-per-user-intent.md): its params extend `Keyed`, or it is one
of the few that carry an id of their own, recorded with what they change. A method that only reads
is named here."""

from atlas.api.contracts.registry import METHODS
from atlas.api.contracts.request_keys import Keyed

# Methods that change nothing: what they answer is read, or a ticket, a challenge or a cached
# rendering made for the asking.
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
        "atlas_mailbox.list",
        "auto_review.numbers",
        "auto_review.read",
        "balance.read",
        "brief.settings",
        "calendar.free_busy",
        "calendar.list",
        "campaign.get",
        "campaign.list",
        "can.list",
        "canvas.get",
        "canvas.image",
        "canvas.refresh",
        "coding_job.list",
        # The card's Open: the job's work read where it runs, never claiming its task.
        "coding_job.work",
        "compose.app_act",
        # Wakes the cloud computer ahead, as opening the Screen may, and changes nothing else.
        "computer.presence",
        "connect_card.list",
        "connection.list",
        "connector.list",
        "cost.read",
        "discovery.status",
        "doc.get",
        "document.get",
        "document.list",
        "execution.get",
        "execution.list",
        "financial.summary",
        "finance.picture",
        "github.repositories",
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
        "open_item.list",
        "page.history",
        "page.suggest",
        "passkey.begin",
        "permission_levels.read",
        "ping",
        "prompt.status",
        "prospect_list.list",
        "prospect_list.rows",
        "rep.business_address",
        "rep.export",
        "rep.get",
        "request.status",
        "research.feed_list",
        "research.sources",
        "rolodex.history",
        "rolodex.linkedin_file",
        "rolodex.page",
        "rolodex.pages",
        "rolodex.source",
        "routine.cards",
        "routine.list",
        "routine.read",
        "routine.run_words",
        "routine.suggestions",
        "routine.templates",
        "routine.upcoming",
        "saved_login.list",
        "screen.endings",
        "screen.open",
        "screen.state",
        "model_key.get",
        "model_key.models",
        "model_key.programs",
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
        "starters.today",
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
        "vault.list",
        "voice_memo.audio",
        "voice_memo.segments",
        "webhook.history",
        "webhook.list",
        "worth.tally",
    }
)

# Methods that change only a lease, so a repeat gets what the first would have once the lease
# ends, and nothing is done twice: a key would write a row on each of the desktop's polls.
LEASES = frozenset({"notification.claim"})

# Methods that change something under an id of their own, recorded in the same transaction as the
# change, which the general request key would only repeat: the field that carries it.
OWN_KEYS = {
    "prompt.submit": "client_message_id",
    "approval.decide": "decision_id",
    # A card group's press: each card's decision is recorded under it and the card's id.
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
