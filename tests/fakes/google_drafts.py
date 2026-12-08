"""A fake Gmail mailbox's drafts, as Gmail keeps them: a draft keeps its id while its message is
replaced, by the engine (`drafts.update`) or by the user rewording it in Gmail (`reword`), and each
message it holds has an id of its own, so a changed draft reads with a new message id."""

from email.message import EmailMessage

import httpx

from tests.fakes.google_data import Json, Mailbox, Sent, parsed_sent


def draft_answer(
    mailbox: Mailbox, method: str, path: str, body: Json, serial: int
) -> httpx.Response | None:
    """Gmail's answer to a request for the mailbox's drafts, labels, or draft message modify; None
    for any other path."""
    if path == "/labels" and method == "GET":
        labels = [{"id": lid, "name": name} for lid, name in mailbox.labels.items()]
        return httpx.Response(200, json={"labels": labels})
    if path == "/labels" and method == "POST":
        name = str(body.get("name", ""))
        if any(existing.lower() == name.lower() for existing in mailbox.labels.values()):
            error = {"code": 409, "message": "Label name exists or conflicts."}
            return httpx.Response(
                409, json={"error": {**error, "errors": [{"reason": "conflict"}]}}
            )
        lid = f"Label_{serial}"
        mailbox.labels[lid] = name
        return httpx.Response(200, json={"id": lid, "name": name})
    if path.startswith("/messages/") and path.endswith("/modify") and method == "POST":
        message_id = path.removeprefix("/messages/").removesuffix("/modify")
        if message_id not in mailbox.draft_messages:
            return _not_found()
        at = mailbox.draft_messages.index(message_id)
        added = [str(lid) for lid in body.get("addLabelIds", [])]
        for lid in added:
            if lid not in mailbox.labels:
                error = {"code": 400, "message": f"Invalid label: {lid}"}
                return httpx.Response(
                    400, json={"error": {**error, "errors": [{"reason": "invalidArgument"}]}}
                )
        for lid in added:
            if lid not in mailbox.draft_labels[at]:
                mailbox.draft_labels[at].append(lid)
        return httpx.Response(
            200,
            json={
                "id": message_id,
                "threadId": mailbox.drafts[at].thread_id,
                "labelIds": list(mailbox.draft_labels[at]),
            },
        )
    if path == "/drafts" and method == "POST":
        draft = parsed_sent(body.get("message", {}))
        mailbox.drafts.append(draft)
        mailbox.draft_ids.append(f"draft-{serial}")
        mailbox.draft_messages.append(f"draft-message-{serial}")
        mailbox.draft_labels.append(["DRAFT"])
        return _draft_json(mailbox, f"draft-{serial}")
    if not path.startswith("/drafts/"):
        return None
    draft_id = path.removeprefix("/drafts/")
    if draft_id not in mailbox.draft_ids:
        return _not_found()
    if method == "GET":
        return _draft_json(mailbox, draft_id)
    if method == "PUT":
        # drafts.update replaces the draft's whole message, keeping its id.
        at = mailbox.draft_ids.index(draft_id)
        mailbox.drafts[at] = parsed_sent(body.get("message", {}))
        mailbox.draft_messages[at] = f"draft-message-{serial}"
        mailbox.draft_labels[at] = ["DRAFT"]
        return _draft_json(mailbox, draft_id)
    return None


def reword(mailbox: Mailbox, draft_id: str, text: str) -> None:
    """The user rewrote the draft's words in Gmail, which saves it as a new message."""
    at = mailbox.draft_ids.index(draft_id)
    was = mailbox.drafts[at]
    message = EmailMessage()
    for name, value in was.message.items():
        if name.lower() not in {"content-type", "content-transfer-encoding", "mime-version"}:
            message[name] = value
    message.set_content(text)
    mailbox.drafts[at] = Sent(message, was.thread_id)
    mailbox.draft_messages[at] = f"{mailbox.draft_messages[at]}-reworded"


def _draft_json(mailbox: Mailbox, draft_id: str) -> httpx.Response:
    at = mailbox.draft_ids.index(draft_id)
    message = {
        "id": mailbox.draft_messages[at],
        "threadId": mailbox.drafts[at].thread_id,
        "labelIds": list(mailbox.draft_labels[at]),
    }
    return httpx.Response(200, json={"id": draft_id, "message": message})


def _not_found() -> httpx.Response:
    error = {"code": 404, "message": "Requested entity was not found."}
    return httpx.Response(404, json={"error": {**error, "errors": [{"reason": "notFound"}]}})


def clear(mailbox: Mailbox) -> None:
    """Clear every saved draft from `mailbox`."""
    mailbox.drafts.clear()
    mailbox.draft_ids.clear()
    mailbox.draft_messages.clear()
    mailbox.draft_labels.clear()


def label_names(mailbox: Mailbox) -> list[set[str]]:
    """Each saved draft's label names on `mailbox`, in order."""
    return [{mailbox.labels.get(lid, lid) for lid in labels} for labels in mailbox.draft_labels]
