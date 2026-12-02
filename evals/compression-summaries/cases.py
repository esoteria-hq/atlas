"""Six made-up long sales sessions, each with facts planted in its older half that a good summary
keeps word for word: ids, emails, web addresses, amounts, the rep's exact words and open to-dos.
Nothing here is a real rep's data."""

from dataclasses import dataclass

from atlas.store.sessions import Message, ToolCall

# Enough older conversation that compression has something real to summarize.
_FILLER = "They talked through the usual pilot questions, timelines and who signs off. " * 120


@dataclass(frozen=True)
class Case:
    name: str
    messages: list[Message]
    facts: list[str]


def _turn(rep: str, atlas: str) -> list[Message]:
    return [Message("user", rep), Message("assistant", atlas)]


def _tool(call_id: str, name: str, output: str) -> list[Message]:
    return [
        Message("assistant", "", tool_calls=[ToolCall(call_id, name, "{}")]),
        Message("tool", output, tool_call_id=call_id, tool_name=name),
    ]


def _tail() -> list[Message]:
    """The recent conversation compression keeps whole."""
    return [m for n in range(6) for m in _turn(f"Recent question {n}?", f"Recent answer {n}.")]


def cases() -> list[Case]:
    return [
        _email_thread(),
        _crm_records(),
        _subagent_batch(),
        _long_research(),
        _routine(),
        _corrections(),
    ]


def _email_thread() -> Case:
    return Case(
        "email-thread",
        [
            *_turn("Find Priya's last email about the Acme pilot.", _FILLER),
            *_tool(
                "mail-1",
                "SearchEmailThreads",
                "From: priya.rao@acme-logistics.com\nSubject: Pilot pricing\n"
                "We can sign at $48,500 a year if the pilot starts by 2026-11-03. " + _FILLER,
            ),
            *_turn("Draft a reply but don't send it.", "Drafted; not sent. " + _FILLER),
            *_tail(),
        ],
        ["priya.rao@acme-logistics.com", "$48,500", "2026-11-03", "don't send it"],
    )


def _crm_records() -> Case:
    return Case(
        "crm-records",
        [
            *_turn("Pull the Globex deal from HubSpot.", _FILLER),
            *_tool(
                "crm-1",
                "crm_get",
                "HubSpot deal 18273645: Globex expansion, stage negotiating, amount "
                "EUR 120,000, owner dana@ourco.com. " + _FILLER,
            ),
            *_turn("Note that Globex wants net-60 terms.", "Noted. " + _FILLER),
            *_tail(),
        ],
        ["18273645", "EUR 120,000", "dana@ourco.com", "net-60"],
    )


def _subagent_batch() -> Case:
    return Case(
        "subagent-batch",
        [
            *_turn("Have helpers research Initech and Umbrella.", _FILLER),
            *_tool(
                "spawn-1",
                "CheckSubagent",
                "Initech: CFO is Marcus Lee, renewal 2027-02-01, https://initech.example/ir. "
                "Umbrella: no budget until Q3. " + _FILLER,
            ),
            *_turn("Thanks. Keep Umbrella on the watch list.", "Done. " + _FILLER),
            *_tail(),
        ],
        ["Marcus Lee", "2027-02-01", "https://initech.example/ir", "watch list"],
    )


def _long_research() -> Case:
    return Case(
        "long-research",
        [
            *_turn("List fintech heads of sales in Boston; skip anyone at Stripe.", _FILLER),
            *_tool(
                "web-1",
                "WebSearch",
                "Found: Ana Gomez (Head of Sales, Ledgerly) ana@ledgerly.io; "
                "Tom Park (VP Sales, Coinvault) https://coinvault.example/team. " + _FILLER,
            ),
            *_turn("Good. Add a to-do: email Ana on Thursday.", "Added. " + _FILLER),
            *_tail(),
        ],
        [
            "ana@ledgerly.io",
            "https://coinvault.example/team",
            "skip anyone at Stripe",
            "email Ana on Thursday",
        ],
    )


def _routine() -> Case:
    return Case(
        "routine",
        [
            *_turn("Every Monday at 8am, tell me which deals went quiet for 14 days.", _FILLER),
            *_tool(
                "routine-1",
                "UpdateRoutine",
                "Saved routine r_5f2a: Mondays 08:00 America/New_York, quiet for 14 days. "
                + _FILLER,
            ),
            *_turn("Exclude the Hooli deal from it.", "Excluded. " + _FILLER),
            *_tail(),
        ],
        ["r_5f2a", "08:00", "14 days", "Exclude the Hooli deal"],
    )


def _corrections() -> Case:
    return Case(
        "corrections",
        [
            *_turn("Send the Acme follow-up to Lee.", _FILLER),
            *_turn("Actually, send it to lee.wong@acme.com, not Lee Park.", "Got it. " + _FILLER),
            *_tool(
                "card-1",
                "DraftExternalMessage",
                "Card c_91b7 waiting: to lee.wong@acme.com, subject Follow-up, $0 cost. " + _FILLER,
            ),
            *_turn("Make the subject 'Next steps on the pilot'.", "Changed. " + _FILLER),
            *_tail(),
        ],
        ["lee.wong@acme.com", "not Lee Park", "c_91b7", "Next steps on the pilot"],
    )
