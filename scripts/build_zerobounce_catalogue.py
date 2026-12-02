"""Builds atlas/integrations/catalogues/zerobounce.json from ZeroBounce's API documentation
(`https://www.zerobounce.net/docs`, read 2026-10-12), which publishes no OpenAPI description: each
method below is written from its page, under its real-time API's base
(`https://api.zerobounce.net/v2`), where every method takes the key as its `api_key` query
parameter but the batch check, which takes it in its JSON body (`key_in_body`).

Left out: its bulk file API (`bulkapi.zerobounce.net`: files sent as multipart uploads, results
answered as CSV files, file deletes, and `return_url`, which has ZeroBounce call another address),
its allow and block rule changes (sent only as forms, the key among the form's fields; deleting a
rule is a delete), its list evaluator (a file too), and its Warmup API (another base and its own
key; it sends email from the rep's mailboxes).

Run by hand when ZeroBounce's API changes (`uv run python scripts/build_zerobounce_catalogue.py`),
and commit the result: Atlas never fetches anything at runtime.
"""

from catalogue_steps import CATALOGUES, Json, check_unique_ids, parameter, write_catalogue

SOURCE = "https://www.zerobounce.net/docs"
OUT = CATALOGUES / "zerobounce.json"

_EMAIL = "the email address"
_STATUSES = (
    "Its status is valid, invalid, catch-all, unknown, spamtrap, abuse or do_not_mail, with a"
    " sub-status saying why (mailbox_not_found, role_based, disposable, greylisted…)"
)


def _method(
    method_id: str,
    path: str,
    about: str,
    *,
    query: Json | None = None,
    required: tuple[str, ...] = (),
    body: Json | None = None,
    http_method: str = "GET",
    hints: str = "",
    key_in_body: bool = False,
) -> Json:
    """One method: its query parameters as `{name: "type: what it is"}`, those in `required`
    required; its JSON body's fields alike. Every method only reads: none changes anything of the
    rep's in ZeroBounce."""
    parameters: Json = {}
    for name, described in (query or {}).items():
        kind, _, words = str(described).partition(": ")
        parameters[name] = parameter("query", kind, words, required=name in required)
    entry: Json = {
        "id": method_id,
        "method": http_method,
        "path": path,
        "family": "",
        "about": about,
        "parameters": parameters,
        "reads": True,
    }
    if body:
        entry["body"] = body
    if hints:
        entry["hints"] = hints
    if key_in_body:
        entry["key_in_body"] = True
    return entry


METHODS: tuple[Json, ...] = (
    _method(
        "validate",
        "/validate",
        f"Check whether an email address is deliverable, in real time. {_STATUSES}; with the"
        " domain's age, its mail server and the owner's name where known. 1 credit, none for an"
        " unknown result.",
        query={
            "email": f"string: {_EMAIL} to check",
            "ip_address": "string: the IP address it signed up from, if known",
            "timeout": "integer: seconds allowed for the check, 3 to 60 (30 when left out); past"
            " it the result is unknown",
            "activity_data": "boolean: true to add when the inbox was last active",
            "verify_plus": "boolean: true to check it with Verify+, whatever the account's setting",
        },
        required=("email",),
        hints="verify check validate an email address deliverable bounce valid",
    ),
    _method(
        "validateBatch",
        "/validatebatch",
        "Check several email addresses at once, up to 100 (one address: validate), in real time:"
        f" each answered as validate answers it. {_STATUSES}. 1 credit each, none for an unknown"
        " result.",
        body={
            "email_batch": "array: up to 100 addresses, each {email_address, ip_address (or null)}",
            "timeout": "integer: seconds allowed for the whole batch, 10 to 120",
            "activity_data": "boolean: true to add when each inbox was last active",
            "verify_plus": "boolean: true to check them with Verify+, whatever the account's"
            " setting",
        },
        http_method="POST",
        hints="verify check validate many email addresses list bulk deliverable bounce",
        key_in_body=True,
    ),
    _method(
        "guessFormat",
        "/guessformat",
        "Find a person's business email from their name and their company's domain or name, with"
        " ZeroBounce's confidence in it (HIGH, MEDIUM, LOW); given a domain without a name, the"
        " email formats the domain uses (domain search). 20 credits if it finds one, none when"
        " it can't tell.",
        query={
            "domain": "string: the company's email domain (or give company_name)",
            "company_name": "string: the company's name, when the domain isn't known",
            "first_name": "string: their first name",
            "middle_name": "string: their middle name",
            "last_name": "string: their last name",
        },
        hints="find someone's work email address from their name and company domain search"
        " email format pattern",
    ),
    _method(
        "getActivity",
        "/activity",
        "When an email inbox was last active (within 30, 60, 90, 180 or 365 days, or longer ago)"
        " and when ZeroBounce first saw it: a long-quiet inbox is a poor cold-email target. Needs"
        " ZeroBounce ONE. A credit when it finds activity, none when it finds none.",
        query={"email": f"string: {_EMAIL}"},
        required=("email",),
        hints="last active engagement inbox activity recent",
    ),
    _method(
        "getScore",
        "/scoring",
        "ZeroBounce's A.I. quality score for an email address (0 to 10, higher is better), which"
        " tells catch-all addresses apart. 1 credit.",
        query={"email": f"string: {_EMAIL}"},
        required=("email",),
        hints="score quality catch-all rating",
    ),
    _method(
        "getCredits",
        "/getcredits",
        "The credits left in your ZeroBounce account. Free.",
        hints="my credits balance left",
    ),
    _method(
        "getApiUsage",
        "/getapiusage",
        "Your API key's use between two dates: how many checks it made and how many came back"
        " valid, invalid, catch-all, do-not-mail, spamtrap or unknown, by sub-status. Free.",
        query={
            "start_date": "string: from, yyyy-mm-dd",
            "end_date": "string: to, yyyy-mm-dd",
        },
        required=("start_date", "end_date"),
        hints="usage how many checks statistics",
    ),
    _method(
        "listFilters",
        "/filters/list",
        "Your allow and block rules: the emails, domains, MX records and TLDs ZeroBounce always"
        " marks valid (allow) or do_not_mail (block). Free.",
        hints="allow list block list rules",
    ),
)


def main() -> None:
    check_unique_ids(METHODS)
    operations = sorted(METHODS, key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": SOURCE, "operations": operations})
    print(f"wrote {len(operations)} ZeroBounce methods to {OUT}")


if __name__ == "__main__":
    main()
