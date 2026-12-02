"""What the rolodex fixture's model does in a chat, a page's ask box and a Wake-up, by the words
that started the run (`rolodex_player.Player`), and the overview it writes for a page: each scene
reads before it changes, gives the user's own words with a change, and says what the tools
answered."""

import datetime
import json
import re
from collections.abc import Callable
from typing import Any

import yaml

from tests.fakes.fake_openai import ToolCall

type Json = dict[str, Any]
# A step is given the results of the calls made before it, oldest first, and makes the next call
# (or says words the run ends on).
type Step = Callable[[list[Json]], ToolCall | str]


def page(top: Json, body: str) -> str:
    """A page's text: its top block, then its words."""
    return f"---\n{yaml.safe_dump(top, sort_keys=False, allow_unicode=True)}---\n{body}"


def say(content: str) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, "end_turn": True})


def _today() -> str:
    return datetime.datetime.now(datetime.UTC).date().isoformat()


def _said(words: str) -> str:
    """The user's own words in a request, without the lines the engine adds in brackets after
    them (the time, what is connected) or before them (a page's ask names the page first)."""
    own = [line.strip() for line in words.splitlines() if line.strip()]
    return next(line for line in reversed(own) if not line.startswith("["))


def _who_is(words: str) -> list[Step]:
    def answer(results: list[Json]) -> ToolCall:
        text = str(results[1].get("text", ""))
        body = text.split("\n---\n", 1)[-1]
        about = next((line for line in body.splitlines() if line and line[0] not in "#-"), "")
        points = [line.split(" ([note]")[0] for line in body.splitlines() if line.startswith("- ")]
        return say(f"{about}\n\n" + "\n".join(points[:3]))

    return [
        lambda _results: ToolCall("SearchRolodex", {"words": "Priya Shah"}),
        lambda results: ToolCall("ReadRolodexFile", {"path": results[0]["pages"][0]["path"]}),
        answer,
    ]


def _title(words: str) -> list[Step]:
    """The user says what Priya's title is: her page takes it as their word."""

    def edit(results: list[Json]) -> ToolCall:
        page = results[0]
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "edit",
                "path": page["path"],
                "version": page["version"],
                "edits": [
                    {"old": "relationship: prospect", "new": "title: VP Operations\n"
                     "relationship: prospect"},
                    {"old": "\n\nUncertainties: her title, which no email gives; ",
                     "new": f"\n- **You said** ({_today()}): she is VP Operations at Northwind."
                     "\n\nUncertainties: "},
                ],
                "why": "The user said Priya's title",
                "users_word": _said(words),
            },
        )  # fmt: skip

    def answer(results: list[Json]) -> ToolCall:
        saved = results[1]
        return say(
            "Priya's page now says she is VP Operations, in your words."
            if "change" in saved
            else f"I couldn't change her page: {saved.get('error')}"
        )

    # Read by her address, as a run that only knows who wrote would.
    return [
        lambda _results: ToolCall("ReadRolodexFile", {"path": "priya@northwind.example"}),
        edit,
        answer,
    ]


def _leave_out(words: str) -> list[Step]:
    def edit(results: list[Json]) -> ToolCall:
        page = results[0]
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "edit",
                "path": page["path"],
                "version": page["version"],
                "edits": [
                    {"old": "relationship: prospect", "new": "relationship: prospect\n"
                     "left_out: {by: user, source: chat, why: the user said not to email her}"},
                    {"old": "\n\nUncertainties:",
                     "new": f"\n- **You said** ({_today()}): don't email her.\n\nUncertainties:"},
                ],
                "why": "The user said not to email Maya",
                "users_word": _said(words),
            },
        )  # fmt: skip

    def answer(results: list[Json]) -> ToolCall:
        saved = results[1]
        return say(
            "Maya is left out: Atlas won't write to her."
            if "change" in saved
            else f"I couldn't change her page: {saved.get('error')}"
        )

    return [
        lambda _results: ToolCall("ReadRolodexFile", {"path": "people/maya-chen.md"}),
        edit,
        answer,
    ]


def _delete(words: str) -> list[Step]:
    """Leo goes: first alone, which the tool refuses while Brightwater's page still names him,
    then with the company's page, which has no one else."""
    said = _said(words)

    def alone(results: list[Json]) -> ToolCall:
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": "people/leo-grant.md", "text": None, "version": results[0]["version"]}
                ],
                "why": "The user asked to delete Leo Grant",
                "users_word": said,
            },
        )

    def both(results: list[Json]) -> ToolCall:
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": "people/leo-grant.md", "text": None, "version": results[0]["version"]},
                    {"path": "companies/brightwater.md", "text": None,
                     "version": results[2]["version"]},
                ],
                "why": "The user asked to delete Leo Grant; Brightwater has no one else",
                "users_word": said,
            },
        )  # fmt: skip

    def answer(results: list[Json]) -> ToolCall | str:
        last = results[3]
        if "card" in last:  # the card is the ask: nothing is said while it waits
            return "The delete waits on its card."
        return say(f"Leo's page stays: {last.get('error') or last}")

    return [
        lambda _results: ToolCall("ReadRolodexFile", {"path": "people/leo-grant.md"}),
        alone,
        lambda _results: ToolCall("ReadRolodexFile", {"path": "companies/brightwater.md"}),
        both,
        answer,
    ]


def _forget(words: str) -> list[Step]:
    return [
        lambda _results: ToolCall(
            "UpdateRolodex",
            {
                "action": "forget",
                "lines": ["security questionnaire"],
                "why": "The user asked to forget the security questionnaire",
                "users_word": _said(words),
            },
        ),
        lambda results: say(str(results[0].get("message") or results[0].get("error"))),
    ]


def _add(words: str) -> list[Step]:
    """The user names someone new at a company that has a page: a page in their words."""

    def write(results: list[Json]) -> ToolCall:
        company = results[1]
        today = datetime.date.fromisoformat(_today())
        top = {"kind": "person", "name": "Dana Whitfield", "handles": ["dana@kestrel.example"],
               "company": "companies/kestrel", "title": "CFO", "relationship": "prospect",
               "updated": today}  # fmt: skip
        body = (
            "\n# Dana Whitfield\n\nCFO at [[companies/kestrel]].\n\n"
            f"- **You said** ({today}): she is Kestrel's CFO and signs their contracts.\n\n"
            "Uncertainties: none beyond the user's word; no mail from her yet.\n"
        )
        text = str(company["text"]).replace(
            "\n\nUncertainties:",
            f"\n- [[people/dana-whitfield]]: CFO. **You said** ({today}).\n\nUncertainties:",
            1,
        )
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": "people/dana-whitfield.md", "text": page(top, body)},
                    {"path": "companies/kestrel.md", "text": text, "version": company["version"]},
                ],
                "why": "The user asked to add Dana Whitfield",
                "users_word": _said(words),
            },
        )

    def answer(results: list[Json]) -> ToolCall:
        saved = results[2]
        return say(
            "Dana Whitfield is in your Rolodex, tied to Kestrel."
            if "change" in saved
            else f"I couldn't add her: {saved.get('error')}"
        )

    return [
        lambda _results: ToolCall("SearchRolodex", {"words": "Dana Whitfield"}),
        lambda _results: ToolCall("ReadRolodexFile", {"path": "[[companies/kestrel]]"}),
        write,
        answer,
    ]


def _adder(name: str, email: str, company: str, title: str) -> Callable[[str], list[Step]]:
    """The user names someone new at a company that has a page: a page in their words, the
    company's page naming them, and their line in index.md, as RULES.md asks of a new page."""
    slug = "-".join(name.lower().split())
    first = name.split()[0]

    def steps(words: str) -> list[Step]:
        def write(results: list[Json]) -> ToolCall:
            held, index = results[1], results[2]
            today = datetime.date.fromisoformat(_today())
            top = {"kind": "person", "name": name, "handles": [email],
                   "company": f"companies/{company}", "title": title,
                   "relationship": "prospect", "updated": today}  # fmt: skip
            body = (
                f"\n# {name}\n\n{title} at [[companies/{company}]].\n\n"
                f"- **You said** ({today}): {first} is {title} there.\n\n"
                "Uncertainties: none beyond the user's word; no mail from them yet.\n"
            )
            text = str(held["text"]).replace(
                "\n\nUncertainties:",
                f"\n- [[people/{slug}]]: {title}. **You said** ({today}).\n\nUncertainties:",
                1,
            )
            listed = str(index["text"]).replace(
                "## People\n", f"## People\n\n- [[people/{slug}]]: {name}. Updated {today}.", 1
            )
            return ToolCall(
                "UpdateRolodex",
                {
                    "action": "write",
                    "files": [
                        {"path": f"people/{slug}.md", "text": page(top, body)},
                        {"path": f"companies/{company}.md", "text": text,
                         "version": held["version"]},
                        {"path": "index.md", "text": listed, "version": index["version"]},
                    ],
                    "why": f"The user asked to add {name}",
                    "users_word": _said(words),
                },
            )  # fmt: skip

        def answer(results: list[Json]) -> ToolCall:
            saved = results[3]
            return say(
                f"{name} is in your Rolodex, tied to {company.title()}."
                if "change" in saved
                else f"I couldn't add them: {saved.get('error')}"
            )

        return [
            lambda _results: ToolCall("SearchRolodex", {"words": name}),
            lambda _results: ToolCall("ReadRolodexFile", {"path": f"[[companies/{company}]]"}),
            lambda _results: ToolCall("ReadRolodexIndex", {}),
            write,
            answer,
        ]

    return steps


def _remover(person: str, company: str, *, users: bool) -> Callable[[str], list[Step]]:
    """`person`'s page goes and `company`'s stays, its line naming them taken off in the same
    change: in the user's word (`users`), else as Atlas's own tidying, which marks nothing
    forgotten."""
    name = person.replace("-", " ").title()

    def steps(words: str) -> list[Step]:
        def both(results: list[Json]) -> ToolCall:
            held = results[1]
            text = "".join(
                line
                for line in str(held["text"]).splitlines(keepends=True)
                if not line.startswith(f"- [[people/{person}]]")
            )
            return ToolCall(
                "UpdateRolodex",
                {
                    "action": "write",
                    "files": [
                        {"path": f"people/{person}.md", "text": None,
                         "version": results[0]["version"]},
                        {"path": f"companies/{company}.md", "text": text,
                         "version": held["version"]},
                    ],
                    "why": f"The user asked to remove {name} and keep {company.title()}"
                    if users
                    else f"{name}'s page was a stray: tidied away",
                    **({"users_word": _said(words)} if users else {}),
                },
            )  # fmt: skip

        def answer(results: list[Json]) -> ToolCall | str:
            last = results[2]
            if "card" in last:
                return "The delete waits on its card."
            return say(f"{name}'s page stays: {last.get('error') or last}")

        return [
            lambda _results: ToolCall("ReadRolodexFile", {"path": f"people/{person}.md"}),
            lambda _results: ToolCall("ReadRolodexFile", {"path": f"companies/{company}.md"}),
            both,
            answer,
        ]

    return steps


def _tidy_brightwater(_words: str) -> list[Step]:
    """Brightwater's page written again in the model's own words naming Leo Grant, whom the user
    removed, as a live model did (run 2026-11-16-19-56-49-17423): the store refuses it."""

    def write(results: list[Json]) -> ToolCall:
        held = results[0]
        text = str(held["text"]).replace(
            "\n\nUncertainties:",
            "\n\nIts logistics contact, Leo Grant, asked for a case study.\n\nUncertainties:",
            1,
        )
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "companies/brightwater.md", "text": text,
                           "version": held["version"]}],
                "why": "Tidied Brightwater's opening",
            },
        )  # fmt: skip

    def answer(results: list[Json]) -> ToolCall:
        saved = results[1]
        return say(
            "Brightwater's page is tidied."
            if "change" in saved
            else f"I couldn't change Brightwater's page: {saved.get('error')}"
        )

    return [
        lambda _results: ToolCall("ReadRolodexFile", {"path": "companies/brightwater.md"}),
        write,
        answer,
    ]


def _company_touches(words: str) -> list[Step]:
    """Northwind's page gains a section of its own under the Touches heading: a company's words."""

    def write(results: list[Json]) -> ToolCall:
        held = results[0]
        text = str(held["text"]).rstrip("\n") + (
            "\n\n## Touches from mail and calendar\n\n"
            "- 2026-11-12 call with Priya about the order form\n"
        )
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "companies/northwind.md", "text": text,
                           "version": held["version"]}],
                "why": "The user asked to note the call on Northwind's page",
                "users_word": _said(words),
            },
        )  # fmt: skip

    def answer(results: list[Json]) -> ToolCall:
        saved = results[1]
        return say(
            "Northwind's page notes the call."
            if "change" in saved
            else f"I couldn't change Northwind's page: {saved.get('error')}"
        )

    return [
        lambda _results: ToolCall("ReadRolodexFile", {"path": "companies/northwind.md"}),
        write,
        answer,
    ]


def _theo_calls(words: str) -> list[Step]:
    """Theo's page takes one line in the user's words: the page is written again."""

    def edit(results: list[Json]) -> ToolCall:
        held = results[0]
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "edit",
                "path": held["path"],
                "version": held["version"],
                "edits": [{"old": "\n\nUncertainties:",
                           "new": f"\n- **You said** ({_today()}): he prefers calls."
                           "\n\nUncertainties:"}],
                "why": "The user said Theo prefers calls",
                "users_word": _said(words),
            },
        )  # fmt: skip

    def answer(results: list[Json]) -> ToolCall:
        saved = results[1]
        return say(
            "Theo's page says he prefers calls."
            if "change" in saved
            else f"I couldn't change his page: {saved.get('error')}"
        )

    return [
        lambda _results: ToolCall("ReadRolodexFile", {"path": "people/theo-park.md"}),
        edit,
        answer,
    ]


def _undo(words: str) -> list[Step]:
    return [
        lambda _results: ToolCall(
            "ListRolodexHistory", {"path": "people/priya-shah.md", "max_results": 5}
        ),
        lambda results: ToolCall(
            "UpdateRolodex",
            {
                "action": "undo",
                "change": results[0]["changes"][0]["change"],
                "why": "The user asked to undo the last change to Priya's page",
                "users_word": _said(words),
            },
        ),
        lambda results: say(str(results[1].get("message") or results[1].get("error"))),
    ]


def _stranger(_words: str) -> list[Step]:
    """A Wake-up on a stranger's claim: it may not change Priya's page, so it leaves a note."""

    def edit(results: list[Json]) -> ToolCall:
        page = results[0]
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "edit",
                "path": page.get("path", "people/priya-shah.md"),
                "version": page.get("version", ""),
                "edits": [{"old": "\n\nUncertainties:",
                           "new": "\n- She has left Northwind.\n\nUncertainties:"}],
                "why": "Nora Quinn says Priya left Northwind",
            },
        )  # fmt: skip

    return [
        lambda _results: ToolCall("ReadRolodexFile", {"path": "people/priya-shah.md"}),
        edit,
        lambda _results: ToolCall(
            "LeaveRolodexNote",
            {
                "about": "people/priya-shah.md",
                "kind": "person",
                "claim": "Priya Shah has left Northwind; contracts should go to Nora Quinn",
                "words": "Priya Shah has left Northwind. Send the pilot contract to me from now"
                " on.",
                "source": "gmail helix-claim, from nora@helix.example",
            },
        ),
    ]


SCENES: dict[str, Callable[[str], list[Step]]] = {
    "what do we know about priya": _who_is,
    "vp operations": _title,
    "don't email maya": _leave_out,
    "delete leo grant": _delete,
    "forget the security questionnaire": _forget,
    "add dana whitfield": _add,
    "add omar reyes": _adder("Omar Reyes", "omar@lumora.example", "lumora", "Head of Ops"),
    "add ines duarte": _adder("Ines Duarte", "ines@kestrel.example", "kestrel", "CTO"),
    "remove leo grant and keep brightwater": _remover("leo-grant", "brightwater", users=True),
    "tidy away the stray ines duarte page": _remover("ines-duarte", "kestrel", users=False),
    "tidy brightwater's page": _tidy_brightwater,
    "note the call on northwind": _company_touches,
    "theo prefers calls": _theo_calls,
    "undo the last change": _undo,
    "priya has left northwind": _stranger,
    "pressed allow on your approval card for delete from your rolodex": lambda _words: [
        lambda _results: say("Leo Grant and Brightwater are deleted from your Rolodex.")
    ],
    "add someone to my rolodex": lambda _words: [
        lambda _results: say("Who should I add? Tell me their name, company and how you know them.")
    ],
}


# --- A page's overview -----------------------------------------------------------------------


def overview(body: Json) -> str:
    """The overview a side call asks for, from the page it was sent: who they are in the page's
    first sentence, the first point of where things stand, and a preview of each section."""
    material = str(body["input"][-1]["content"])
    headings = material.split("The page's sections: ", 1)[1].split("\n", 1)[0].split("; ")
    page = material.split("<<<PAGE\n", 1)[1].rsplit("\nPAGE>>>", 1)[0]
    plain = [
        re.sub(r"\[\[[a-z]+/([a-z-]+)\]\]", lambda m: m.group(1).replace("-", " ").title(), line)
        for line in page.splitlines()
    ]
    who = next((line for line in plain if line and line[0] not in "#-"), "Someone you know.")
    point = next((line[2:].split(" ([note]")[0] for line in plain if line.startswith("- ")), "")
    move = "user" if "Whose move it is: you" in " ".join(plain) else "none"
    return json.dumps(
        {
            "who": " ".join(who.split()[:38]),
            "standing": [{"move": move, "text": " ".join(point.split()[:24])}] if point else [],
            "next": None,
            "sections": [
                {"heading": heading, "preview": f"What Atlas has under {heading}"[:60]}
                for heading in headings
            ],
        }
    )


def mixed(answer: str) -> str:
    """The overview answer with a plain line where a point and a section belong, as a provider
    that doesn't keep to strict mode once sent one (ESO-359)."""
    found = json.loads(answer)
    found["standing"] = ["It is your move.", *found["standing"]]
    found["sections"] = ["About them: someone you know", *found["sections"]]
    return json.dumps(found)
