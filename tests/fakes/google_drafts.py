"""A fake Gmail mailbox's drafts, as Gmail keeps them: a draft keeps its id while its message is
replaced, by the engine (`drafts.update`) or by the user rewording it in Gmail (`reword`), and each
message it holds has an id of its own, so a changed draft reads with a new message id."""

from email.message import EmailMessage

import httpx

from tests.fakes.google_data import Draft, Json, Mailbox, Sent, parsed_sent


def draft_answer(
    mailbox: Mailbox, method: str, path: str, body: Json, serial: int
) -> httpx.Response | None:
    """Gmail's answer to a request for the mailbox's drafts, labels, or draft message modify; None
    for any other path."""
    if path == "/labels" and method == "GET":
        labels = [{"id": lid, "name": name} for lid, name in mailbox.label_names_by_id.items()]
        return httpx.Response(200, json={"labels": labels})
    if path == "/labels" and method == "POST":
        name = str(body.get("name", ""))
        if any(existing.lower() == name.lower() for existing in mailbox.label_names_by_id.values()):
            error = {"code": 409, "message": "Label name exists or conflicts."}
            return httpx.Response(
                409, json={"error": {**error, "errors": [{"reason": "conflict"}]}}
            )
        lid = f"Label_{serial}"
        mailbox.label_names_by_id[lid] = name
        return httpx.Response(200, json={"id": lid, "name": name})
    if path.startswith("/messages/") and path.endswith("/modify") and method == "POST":
        message_id = path.removeprefix("/messages/").removesuffix("/modify")
        draft = _by_message_id(mailbox, message_id)
        if draft is None:
            return _not_found()
        added = [str(lid) for lid in body.get("addLabelIds", [])]
        for lid in added:
            if lid not in mailbox.label_names_by_id:
                error = {"code": 400, "message": f"Invalid label: {lid}"}
                return httpx.Response(
                    400, json={"error": {**error, "errors": [{"reason": "invalidArgument"}]}}
                )
        for lid in added:
            if lid not in draft.label_ids:
                draft.label_ids.append(lid)
        return httpx.Response(
            200,
            json={
                "id": message_id,
                "threadId": draft.sent.thread_id,
                "labelIds": list(draft.label_ids),
            },
        )
    if path == "/drafts" and method == "POST":
        draft = Draft(
            id=f"draft-{serial}",
            message_id=f"draft-message-{serial}",
            sent=parsed_sent(body.get("message", {})),
            label_ids=["DRAFT"],
        )
        mailbox.drafts.append(draft)
        return _draft_json(draft)
    if not path.startswith("/drafts/"):
        return None
    draft_id = path.removeprefix("/drafts/")
    draft = _by_id(mailbox, draft_id)
    if draft is None:
        return _not_found()
    if method == "GET":
        return _draft_json(draft)
    if method == "PUT":
        # drafts.update replaces the draft's whole message, keeping its id.
        draft.sent = parsed_sent(body.get("message", {}))
        draft.message_id = f"draft-message-{serial}"
        draft.label_ids = ["DRAFT"]
        return _draft_json(draft)
    return None


def reword(mailbox: Mailbox, draft_id: str, text: str) -> None:
    """The user rewrote the draft's words in Gmail, which saves it as a new message."""
    draft = _by_id(mailbox, draft_id)
    if draft is None:
        raise ValueError(f"Unknown draft: {draft_id}")
    was = draft.sent
    message = EmailMessage()
    for name, value in was.message.items():
        if name.lower() not in {"content-type", "content-transfer-encoding", "mime-version"}:
            message[name] = value
    message.set_content(text)
    draft.sent = Sent(message, was.thread_id)
    draft.message_id = f"{draft.message_id}-reworded"


def _by_id(mailbox: Mailbox, draft_id: str) -> Draft | None:
    return next((draft for draft in mailbox.drafts if draft.id == draft_id), None)


def _by_message_id(mailbox: Mailbox, message_id: str) -> Draft | None:
    return next((draft for draft in mailbox.drafts if draft.message_id == message_id), None)


def _draft_json(draft: Draft) -> httpx.Response:
    message = {
        "id": draft.message_id,
        "threadId": draft.sent.thread_id,
        "labelIds": list(draft.label_ids),
    }
    return httpx.Response(200, json={"id": draft.id, "message": message})


def _not_found() -> httpx.Response:
    error = {"code": 404, "message": "Requested entity was not found."}
    return httpx.Response(404, json={"error": {**error, "errors": [{"reason": "notFound"}]}})


def clear(mailbox: Mailbox) -> None:
    mailbox.drafts.clear()


def label_names(mailbox: Mailbox) -> list[set[str]]:
    return [
        {mailbox.label_names_by_id.get(lid, lid) for lid in draft.label_ids}
        for draft in mailbox.drafts
    ]
