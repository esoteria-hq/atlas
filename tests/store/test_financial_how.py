"""What a card's How? says is the user's words: where each number came from as a source's name and
what it says, never the JSON, ids or escaped text research read, and findings about this card
alone (live 2026-11-07: From showed `"attachments": []` and an outcome id, Assumes cited
"deal 18273645", How sure showed backslash-quotes; later that day it pasted a deal's YAML, a CSV row
and page paths under bare "Prepared card" and "Research record" labels)."""

import json
import re
import sqlite3
import uuid
from contextlib import closing
from typing import Any

import pytest

from atlas.source_refs import SourceRef
from atlas.store import approvals, financial, financial_corrections, sessions
from atlas.store.db import connect
from atlas.store.financial_models import Assessment
from tests.api.rolodex_page_seeds import page
from tests.store.test_financial import NOW, finding, prepare, viewed

HASH = "fda031b484cff8c43028ab637138c9f7d88e0de0df41ab8c5ece6a16fb377ed5"
DEAL: dict[str, Any] = {
    "deal": {"name": "Acme pilot", "amount_cents": 4000000, "outcome_id": HASH, "attachments": []},
    "note": 'Pricing for the pilot is "attached"',
}


def _research(database: sqlite3.Connection, key: str) -> str:
    request = financial.request(database, key)
    assert request
    session = uuid.uuid4().hex
    assert financial.start(database, key, request["revision"], session, NOW)
    financial.remember(
        database,
        session,
        "call_crm",
        json.dumps(DEAL),
        NOW,
        (SourceRef(tool="crm_read", provider="HubSpot"),),
    )
    return session


def _assessed(**changes: Any) -> Assessment:
    data = finding().model_dump(mode="json")
    data["evidence"] = [
        *data["evidence"],
        {"source": "card", "quote": '"subject": "order-7"'},
        {"source": "call_crm", "quote": '"name": "Acme pilot"'},
        {"source": "call_crm", "quote": '"amount_cents": 4000000'},
        {"source": "call_crm", "quote": f'"outcome_id": "{HASH}"'},
        {"source": "call_crm", "quote": '"attachments": []'},
        {"source": "call_crm", "quote": 'Pricing for the pilot is \\"attached\\"'},
    ]
    data.update(changes)
    return Assessment.model_validate(data)


def test_where_the_figure_came_from_reads_as_each_sources_name_and_its_words() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = _research(database, key)

        financial.submit(database, session, _assessed(), NOW)

        sources = viewed(database, key)["assessment"]["sources"]
        # A source named already with its words is never named again bare; the card is named once.
        assert sources == [
            "Your email to client@example.test about order-7",
            "HubSpot: Acme pilot",
            'HubSpot: Pricing for the pilot is "attached"',
        ]
        said = " ".join(sources)
        for raw in ('": ', "[]", "\\", HASH, "amount_cents", "{"):
            assert raw not in said


ACME_PAGE = (
    "---\nkind: company\nname: Acme\ndeals:\n- name: Acme pilot\n  stage: negotiating\n"
    "  crm_stage: Proposal\n  amount: 40000\n  currency: USD\n  people:\n  - people/priya-shah\n"
    "---\n\n# Acme\n\nThe pilot is waiting on Priya's security review.\n"
)
DEAL_BLOCK = (
    "- name: Acme pilot\n  stage: negotiating\n  crm_stage: Proposal\n  amount: 40000\n"
    "  currency: USD\n  people:\n  - people/priya-shah"
)
CSV_ROW = (
    "Marcus Lee,marcus@globex.com,Globex,Head of Procurement,Globex renewal,Negotiation,22500,USD"
)
EARLIER = (
    "The CRM export carries one deal: the Globex renewal, 22,500 USD, in negotiation with "
    "people/marcus-lee , who heads procurement there."
)


def _email_marcus(database: sqlite3.Connection) -> str:
    """`prepare`'s card, to Marcus Lee at Globex; its key."""
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="test", now=NOW)
    card = approvals.create_card(
        database,
        session_id=session,
        tool_call_id="prepare",
        connection_id=None,
        account="user@example.test",
        kind="email.send",
        payload={
            "to": ["marcus@globex.com"],
            "subject": "order-7",
            "body": "order-7 pays 800 USD; direct costs 50 USD.",
        },
        summary="Follow up order-7",
        now=NOW,
    )
    return f"approval:{card.id}"


def _read(database: sqlite3.Connection, session: str, call: str, tool: str, answer: Any) -> None:
    """A step of the research that read `answer` with `tool`, with no app account behind it."""
    financial.remember(
        database, session, call, json.dumps(answer), NOW, (SourceRef(tool=tool, call_id=call),)
    )


def test_from_names_each_source_as_the_user_knows_it_never_its_yaml_csv_json_or_paths() -> None:
    # Live 2026-11-07 (J1 case 4) From read `"to": "marcus@globex.com"`, the deal's YAML, a CSV
    # row, "people/marcus-lee", and bare "Prepared card" and "Research record" labels.
    page("people/marcus-lee.md", name="Marcus Lee", handles=["marcus@globex.com"])
    page("companies/acme.md", name="Acme")
    with closing(connect()) as database:
        key = _email_marcus(database)
        request = financial.request(database, key)
        assert request
        session = uuid.uuid4().hex
        assert financial.start(database, key, request["revision"], session, NOW)
        _read(
            database,
            session,
            "c1",
            "ReadRolodexFile",
            {"path": "companies/acme.md", "text": ACME_PAGE},
        )
        _read(
            database,
            session,
            "c2",
            "ReadRolodexFile",
            {"path": "raw/2026/11/up-1.md", "text": f"# CRM export\n\n{CSV_ROW}\n"},
        )
        _read(
            database, session, "c3", "SearchFinancialFindings", {"findings": [{"reason": EARLIER}]}
        )
        _read(
            database, session, "c4", "SearchPastChats", {"snippet": '{"to": "marcus@globex.com"}'}
        )
        data = finding().model_dump(mode="json")
        data["evidence"] = [
            *data["evidence"],
            {"source": "card", "quote": '"to": ["marcus@globex.com"]'},
            {"source": "c1", "quote": DEAL_BLOCK},
            {"source": "c1", "quote": "The pilot is waiting on Priya's security review."},
            {"source": "c2", "quote": CSV_ROW},
            {"source": "c3", "quote": EARLIER},
            {"source": "c4", "quote": '\\"to\\": \\"marcus@globex.com\\"'},
        ]

        financial.submit(database, session, Assessment.model_validate(data), NOW)

        sources = viewed(database, key)["assessment"]["sources"]
        assert sources == [
            "Your email to Marcus Lee about order-7",
            "The Acme pilot deal in your Rolodex",
            "Acme's page in your Rolodex: The pilot is waiting on Priya's security review.",
            "CRM export in your Rolodex",
            "Atlas's earlier money checks: The CRM export carries one deal: the Globex renewal, "
            "22,500 USD, in negotiation with Marcus Lee, who heads procurement there.",
            "Your past chats: marcus@globex.com",
        ]
        said = " ".join(sources)
        for raw in ('"', "name:", "people/", ",22500,", "[", "Prepared card", "Research record"):
            assert raw not in said


def test_the_users_own_figure_reads_as_their_words_once() -> None:
    with closing(connect()) as database:
        key = prepare(database)

        assert financial_corrections.say(database, key, 3_000_000, "USD", None, NOW)

        assert viewed(database, key)["assessment"]["sources"] == ["You said it's worth $30,000"]


def test_how_sure_and_the_rest_read_without_escaped_quotes() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = _research(database, key)

        financial.submit(
            database,
            session,
            _assessed(
                uncertainty='The body says \\"Pricing for the pilot is attached\\" but none is.',
                assumptions=['The pilot is the \\"Acme pilot\\" deal.'],
            ),
            NOW,
        )

        how = viewed(database, key)["assessment"]
        assert how["uncertainty"] == (
            'The body says "Pricing for the pilot is attached" but none is.'
        )
        assert how["assumptions"] == ['The pilot is the "Acme pilot" deal.']


@pytest.mark.parametrize(
    ("field", "words"),
    [
        ("assumptions", ["It is the same deal as the earlier stage change (deal 18273645)."]),
        ("uncertainty", f"The benefit {HASH[:24]} may already count."),
        ("reason", "The amount_cents on the record is the pilot's price."),
        ("goal", "Close what call_crm returned."),
    ],
)
def test_a_finding_that_names_an_id_or_a_field_under_how_is_sent_back(
    field: str, words: Any
) -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = _research(database, key)

        with pytest.raises(ValueError, match="plain words") as refused:
            financial.submit(database, session, _assessed(**{field: words}), NOW)

        assert re.search(r"\d{7,}|[0-9a-f]{16,}|amount_cents|call_crm", str(refused.value))
        assert viewed(database, key)["assessment"] is None


def test_a_finding_that_names_a_rolodex_page_by_its_path_under_how_is_sent_back() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = _research(database, key)

        with pytest.raises(ValueError, match="people/marcus-lee"):
            financial.submit(
                database,
                session,
                _assessed(reason="The renewal is in negotiation with people/marcus-lee."),
                NOW,
            )


def test_an_email_address_or_a_figure_with_its_separators_is_plain_words() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = _research(database, key)

        financial.submit(
            database,
            session,
            _assessed(
                reason="Priya_Shah@acme.com asked for 1,250,000 USD in 2026; see acme.com/a_b.",
            ),
            NOW,
        )

        assert viewed(database, key)["assessment"]["reason"].startswith("Priya_Shah@acme.com")


def test_findings_written_for_how_say_they_are_about_this_card_alone() -> None:
    schema = Assessment.model_json_schema()
    for field in ("reason", "goal", "success_condition", "uncertainty", "assumptions"):
        assert "this card" in schema["properties"][field]["description"]


def test_findings_written_for_how_write_money_as_money() -> None:
    schema = Assessment.model_json_schema()
    for field in ("reason", "goal", "success_condition", "uncertainty", "assumptions"):
        description = schema["properties"][field]["description"]
        assert "$40,000" in description
        assert "cents" in description


# Live 2026-11-07 (L case 1) the Globex Save door read "keep that revenue with the user's
# business", Counts when and How sure "the user's business" and "told the user", and Assumes
# "the earlier book entry of 4,000,000 cents (40,000 USD)".
def test_how_says_you_and_money_as_money() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = _research(database, key)

        financial.submit(
            database,
            session,
            _assessed(
                reason="It keeps a renewal with the user's business.",
                goal="Get the terms to Marcus so the renewal stays with the user's business.",
                success_condition="The renewal is agreed and the user's business keeps it.",
                uncertainty='A past chat reply told the user Globex renews "On 1 December".',
                assumptions=[
                    "The earlier book entry of 4,000,000 cents (40,000 USD) is this same deal.",
                    "A further 80,000 cents is due once the order ships.",
                    "The renewal is 22,500 USD, the add-on 1,250.50 GBP, the rollout 9,500 CHF.",
                ],
            ),
            NOW,
        )

        how = viewed(database, key)["assessment"]
        assert how["reason"] == "It keeps a renewal with your business."
        assert how["goal"] == "Get the terms to Marcus so the renewal stays with your business."
        assert how["success_condition"] == "The renewal is agreed and your business keeps it."
        assert how["uncertainty"] == 'A past chat reply told you Globex renews "On 1 December".'
        assert how["assumptions"] == [
            "The earlier book entry of $40,000 is this same deal.",
            "A further $800 is due once the order ships.",
            "The renewal is $22,500, the add-on £1,250.50, the rollout 9,500 CHF.",
        ]


def test_why_the_amount_is_unknown_says_you() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = _research(database, key)

        financial.submit(
            database,
            session,
            _assessed(
                category="answer",
                identity=None,
                amount=None,
                unknown_reason="The user has not said what the pilot costs.",
            ),
            NOW,
        )

        assert viewed(database, key)["assessment"]["calculation"] == (
            "You have not said what the pilot costs."
        )


def test_a_finding_that_names_the_cards_payload_under_how_is_sent_back() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = _research(database, key)

        with pytest.raises(ValueError, match="payload"):
            financial.submit(
                database,
                session,
                _assessed(uncertainty="The card's own payload contradicts itself."),
                NOW,
            )


# Live 2026-11-07 (K case 5) the Globex Save How? read "Your past chats: meeting.write_up.ready,
# seed-globex, Globex renewal call, 2026-11-07T09:00:00+00:00, 2026-11-07T09:30:00+00:00, # What
# was agreed Globex wants…" and "Globex's page in your Rolodex: **Globex renewal** — …".
WRITE_UP = (
    "# What was agreed\n\nGlobex wants the multi-year price in writing by Friday. Marcus will "
    "sign once it lands.\n\n## Next steps\n- Send the price\n"
)
MEETING = {
    "id": "seed-globex",
    "title": "Globex renewal call",
    "start": "2026-11-07T09:00:00+00:00",
    "end": "2026-11-07T09:30:00+00:00",
}
# The record a Wake-up was handed.
RECORD = json.dumps({"event": "meeting.write_up.ready", "meeting": MEETING, "write_up": WRITE_UP})
PROMISE = json.dumps(
    {
        "event": "quoted_promise.changed",
        "promise": {
            "resource": "people/marcus-lee.md#price",
            "person": "Marcus Lee",
            "what": "Send the **multi-year** price by Friday",
            "due": "2026-11-13",
        },
    }
)
UNKNOWN_EVENT = '"event": "deal.stage.changed", "deal_id": "d-77", "at": "2026-11-07T09:00:00Z"'
DEAL_LINE = (
    "**Globex renewal** — in negotiation, for US$22,500, with [[people/marcus-lee]] as the contact."
)
DOCUMENT = (
    "## Pricing\n\n| Plan | Price |\n|---|---|\n| Multi-year | $20,000 a year |\n\n"
    "* Signed by _Marcus_\n1. Send `the letter`\n\n> See [the terms](https://globex.test/t)."
)
PAST_MESSAGE = {
    "role": "assistant",
    "content": "On 1 December, with a 60-day notice window.",
    "timestamp": "2026-11-07 14:30 IST",
    "session_id": HASH[:32],
    "id": 412,
}


def _from_the_globex_research(evidence: list[dict[str, str]]) -> list[str]:
    """From, for a finding on Marcus's card that cites `evidence` from a step that read past
    chats (c1), Globex's Rolodex page (c2) and a file (c3)."""
    page("people/marcus-lee.md", name="Marcus Lee", handles=["marcus@globex.com"])
    page("companies/globex.md", name="Globex")
    with closing(connect()) as database:
        key = _email_marcus(database)
        request = financial.request(database, key)
        assert request
        session = uuid.uuid4().hex
        assert financial.start(database, key, request["revision"], session, NOW)
        chats = [{"content": RECORD}, {"content": PROMISE}, {"content": f"{{{UNKNOWN_EVENT}}}"}]
        _read(database, session, "c1", "SearchPastChats", {"results": chats, **PAST_MESSAGE})
        _read(
            database,
            session,
            "c2",
            "ReadRolodexFile",
            {"path": "companies/globex.md", "text": f"# Globex\n\n{DEAL_LINE}\n"},
        )
        _read(database, session, "c3", "ReadConnectedFile", {"text": DOCUMENT})
        data = finding().model_dump(mode="json")
        data["evidence"] = [*data["evidence"], *evidence]
        financial.submit(database, session, Assessment.model_validate(data), NOW)
        sources = viewed(database, key)["assessment"]["sources"]
        assert sources[0] == "Your email to Marcus Lee about order-7"
        return sources[1:]


def test_an_event_record_reads_as_what_it_is_with_one_plain_sentence_from_it() -> None:
    escaped = json.dumps(RECORD)[2:-1]  # as a past chat holds it: escaped, its brace cut off

    sources = _from_the_globex_research(
        [
            {"source": "c1", "quote": escaped},
            {"source": "c1", "quote": RECORD},
            {"source": "c1", "quote": UNKNOWN_EVENT},
            {"source": "c1", "quote": PROMISE},
        ]
    )

    assert sources == [
        "The Globex renewal call's write-up: Globex wants the multi-year price in writing by "
        "Friday.",
        "An update Atlas read",
        "A promise on Marcus Lee's page: Send the multi-year price by Friday",
    ]
    said = " ".join(sources)
    for raw in ("meeting.write_up", "seed-globex", "2026-11-", "T09", "#", "deal.stage", "d-77"):
        assert raw not in said


def test_markdown_research_quoted_reads_as_plain_words() -> None:
    sources = _from_the_globex_research(
        [
            {"source": "c2", "quote": DEAL_LINE},
            {"source": "c3", "quote": DOCUMENT},
            {"source": "c1", "quote": json.dumps(PAST_MESSAGE)[1:-1]},
        ]
    )

    assert sources == [
        "Globex's page in your Rolodex: Globex renewal — in negotiation, for US$22,500, with "
        "Marcus Lee as the contact.",
        "Your files: Pricing: Plan, Price; Multi-year, $20,000 a year; Signed by Marcus; Send "
        "the letter; See the terms.",
        "Your past chats: On 1 December, with a 60-day notice window.",
    ]
    said = " ".join(sources)
    for raw in ("**", "|", "---", "`", "_Marcus_", "##", "> ", "2026-11-07", "IST"):
        assert raw not in said


# Live 2026-11-07 (L case 1) From listed the card's own fields one by one: "Your email to Priya
# Shah: email.send · Your email to Priya Shah: priya@acme.com · Your email to Priya Shah: Acme
# pilot: pricing · … · The work behind this card: USD, Acme pilot"; the Contoso invite's read
# "Invite elena@contoso.com: Contoso expansion ... Contoso expansion, ... elena@contoso.com, ...";
# the Globex email's ended "The work behind this card: ... ... Globex renewal".
PRIYA_EMAIL = {
    "to": ["priya@acme.com"],
    "subject": "Acme pilot: pricing",
    "body": "Hi Priya, Pricing for the pilot is attached. Dana",
    "attachments": [],
}
CONTOSO_INVITE = {
    "title": "Contoso expansion",
    "attendees": ["elena@contoso.com"],
    "description": "Numbers for 40 more seats.",
    "start": "2026-11-12T10:00:00+00:00",
    "end": "2026-11-12T10:30:00+00:00",
}
GLOBEX_EMAIL = {
    "to": ["marcus@globex.com"],
    "subject": "Globex renewal: revised terms",
    "body": "The revised renewal terms are attached.",
}
# What Atlas was given with the card (`financial.context`): a figure said for it earlier, and the
# work that made it.
CONTEXT = {
    "legacy_statements": [
        {
            "by": "atlas",
            "amount_cents": 4000000,
            "currency": "USD",
            "book": "grow",
            "basis": "observed",
            "source": "Acme pilot",
        }
    ],
    "original_work": "Send Priya the pilot's pricing she asked for on Tuesday.",
}


def _from_the_card(
    kind: str, payload: dict[str, Any], summary: str, evidence: list[dict[str, str]]
) -> list[str]:
    """From, for a finding on a card of `kind` that cites `evidence` from the card and the work
    behind it (`CONTEXT`)."""
    page("people/priya-shah.md", name="Priya Shah", handles=["priya@acme.com"])
    page("people/elena-ruiz.md", name="Elena Ruiz", handles=["elena@contoso.com"])
    page("people/marcus-lee.md", name="Marcus Lee", handles=["marcus@globex.com"])
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="test", now=NOW)
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="prepare",
            connection_id=None,
            account="user@example.test",
            kind=kind,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
            payload=payload,
            summary=summary,
            now=NOW,
        )
        key = f"approval:{card.id}"
        request = financial.request(database, key)
        assert request
        research = uuid.uuid4().hex
        assert financial.start(database, key, request["revision"], research, NOW)
        financial.remember(database, research, "context", json.dumps(CONTEXT), NOW)
        answer = {
            "category": "answer",
            "reason": "The message moves the deal along.",
            "goal": "Get the deal decided",
            "success_condition": "The buyer decides.",
            "evidence": evidence,
            "unknown_reason": "No price is agreed yet.",
        }
        financial.submit(database, research, Assessment.model_validate(answer), NOW)
        return viewed(database, key)["assessment"]["sources"]


def test_the_card_is_one_source_named_once_in_words() -> None:
    sources = _from_the_card(
        "email.send",
        PRIYA_EMAIL,
        "Email to priya@acme.com: Acme pilot: pricing",
        [
            {"source": "card", "quote": "Email to priya@acme.com: Acme pilot: pricing"},
            {"source": "card", "quote": "email.send"},
            {"source": "card", "quote": "priya@acme.com"},
            {"source": "card", "quote": "Acme pilot: pricing"},
            {"source": "card", "quote": "Hi Priya, Pricing for the pilot is attached. Dana"},
            {
                "source": "context",
                "quote": '"currency": "USD", "book": "grow", "basis": '
                '"observed", "source": "Acme pilot"',
            },
        ],
    )

    assert sources == [
        "Your email to Priya Shah about Acme pilot: pricing",
        "The work behind this card",
    ]


def test_an_invite_is_named_once_for_what_it_is_about() -> None:
    sources = _from_the_card(
        "calendar.change",
        CONTOSO_INVITE,
        "Invite elena@contoso.com: Contoso expansion",
        [
            {
                "source": "card",
                "quote": 'Invite elena@contoso.com: Contoso expansion ... "title": "Contoso '
                'expansion", ... "attendees": ["elena@contoso.com"], ... "description": '
                '"Numbers for 40 more seats."',
            },
        ],
    )

    assert sources == ["Your invite to Elena Ruiz for Contoso expansion"]


def test_the_work_behind_the_card_reads_as_its_words_never_its_fields() -> None:
    sources = _from_the_card(
        "email.send",
        GLOBEX_EMAIL,
        "Email to marcus@globex.com: Globex renewal: revised terms",
        [
            {"source": "card", "quote": "The revised renewal terms are attached."},
            {
                "source": "context",
                "quote": '"by": "atlas", ... "book": "grow", ... "source": "Acme pilot"',
            },
            {
                "source": "context",
                "quote": '"original_work": "Send Priya the pilot\'s pricing she asked for on '
                'Tuesday."',
            },
        ],
    )

    assert sources == [
        "Your email to Marcus Lee about Globex renewal: revised terms",
        "The work behind this card: Send Priya the pilot's pricing she asked for on Tuesday.",
    ]
    said = " ".join(sources)
    for raw in ("...", "email.send", "atlas", "Acme pilot"):
        assert raw not in said
