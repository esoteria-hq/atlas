"""The rolodex fixture's model (`rolodex-engine.py`): it reads each request's conversation and
answers with the next step a model keeping the Rolodex by RULES.md would take, through the real
tools, so what it does next depends on what the tools answered (a version to write at, a refusal
to act on, the rows of a file). A reading reads every thread it is handed, writes a source note
per item and a page per person and company, lists them in index.md and heads log.md; a chat reads
before it answers and changes a page only with the user's words. It knows the fixture's mailbox
as a model would after reading it, and quotes a thread only when the thread's tool result holds
the words. Scripted: it proves the engine's wiring, never a live model's judgment."""

import csv
import datetime
import io
import json
import re
from dataclasses import dataclass, field
from typing import Any

from rolodex_scenes import SCENES, Json, Step, mixed, overview, page  # beside this file

from tests.fakes.fake_openai import Part, ToolCall, conversation, prompt_sent
from tests.fakes.holds import Hold
from tests.fakes.side_calls import is_page_overview_call, is_side_call, is_title_call

ADDRESS = "rep@verification.example"  # allow-word: rep (the fixture account, as in every fixture)
OWN_ADDRESS = "side.inbox@gmail.example"
READING = "# Keeping the Rolodex"
QUIET = "Nothing here needs the user."


@dataclass(frozen=True)
class Known:
    """What the model takes from someone's mail and meetings: their page, or why they get none."""

    slug: str = ""
    name: str = ""
    company: tuple[str, str] | None = None  # the company's slug and name
    relationship: str = "prospect"
    about: str = ""
    # Each line of where things stand; `{thread id}` stands for the link to that item's note.
    standing: tuple[str, ...] = ()
    uncertain: str = "none"
    top: Json = field(default_factory=dict[str, Any])
    deal: Json | None = None
    # A log.md heading in place of a page: its kind (`not kept`, `own`) and why.
    heading: tuple[str, str] | None = None


# Each item the fixture's mail and calendar hold: what it was, and the words a page may quote.
ITEMS: dict[str, tuple[str, str]] = {
    "northwind-intro": (
        "Email from Priya Shah to the user, “Intro: Northwind”.",
        "Our ops team runs 40 sites and the reporting work is all manual today.",
    ),
    "northwind-security": (
        "Email from Priya Shah to the user, “Security review”.",
        "Our IT team signed off the security review.",
    ),
    "northwind-pricing": (
        "Email from Priya Shah to the user, “Pilot pricing”.",
        "We have budget of $30,000 approved for the pilot this quarter. Could you send the "
        "pilot pricing and the order form by Thursday?",
    ),
    "northwind-review": (
        "Meeting “Northwind pilot review” with Priya Shah and Rahul Mehta.",
        "Rahul Mehta (COO, Northwind) signs off the pilot budget.",
    ),
    "kestrel": (
        "Email thread between the user and Theo Park, “Security questionnaire”.",
        "I will send over the security questionnaire answers by Monday.",
    ),
    "lumora": (
        "Email thread from Maya Chen to the user, “Trial for our ops team”.",
        "Any update on the trial access? Our team is ready to start this week.",
    ),
    "brightwater": (
        "Email from Leo Grant to the user, “Expo follow-up”.",
        "Could you send the case study you mentioned for the logistics team?",
    ),
    "orbit-intro": (
        "Email from Zara Ahmed to the user, “Orbit: reporting for 12 sites”.",
        "We run 12 sites and want to see your reporting product. Can we talk next week?",
    ),
}

WORLD: dict[str, Known] = {
    "priya@northwind.example": Known(
        "priya-shah",
        "Priya Shah",
        ("northwind", "Northwind"),
        about="Runs operations at [[companies/northwind]], whose ops team runs 40 sites with "
        "manual reporting; the user met her on an intro call and is selling her a pilot.",
        standing=(
            '- She asked for the pilot pricing and the order form: "Could you send the pilot '
            'pricing and the order form by Thursday?" ({northwind-pricing}). **Whose move it '
            "is: the user's.**",
            '- Budget is approved: "We have budget of $30,000 approved for the pilot this '
            'quarter." ({northwind-pricing})',
            '- "Our IT team signed off the security review." ({northwind-security})',
            "- Met with [[people/rahul-mehta]] at the Northwind pilot review ({northwind-review}).",
        ),
        uncertain="her title, which no email gives; the Thursday she means.",
        top={
            "waiting_on_user": True,
            "owes": [{"who": "user", "what": "send the pilot pricing and the order form"}],
        },
        deal={
            "name": "Northwind pilot",
            "stage": "negotiating",
            "amount": 30000,
            "currency": "USD",
        },
    ),
    "rahul@northwind.example": Known(
        "rahul-mehta",
        "Rahul Mehta",
        ("northwind", "Northwind"),
        about="COO at [[companies/northwind]]; he joins the pilot calls and never writes.",
        standing=(
            '- "Rahul Mehta (COO, Northwind) signs off the pilot budget." ({northwind-review})',
            "- Met with [[people/priya-shah]] and the user at the Northwind pilot review "
            "({northwind-review}).",
        ),
        uncertain="whether he still signs off, since only the meeting's note says so.",
        top={"title": "COO"},
    ),
    "theo@kestrel.example": Known(
        "theo-park",
        "Theo Park",
        ("kestrel", "Kestrel"),
        about="At [[companies/kestrel]]; the user spoke with him and owes him the security "
        "questionnaire answers.",
        standing=(
            '- The user promised: "I will send over the security questionnaire answers by '
            "Monday.\" ({kestrel}). **Whose move it is: the user's.**",
        ),
        uncertain="his title and what Kestrel is evaluating, which the thread doesn't say.",
        top={"owes": [{"who": "user", "what": "send the security questionnaire answers"}]},
    ),
    "maya@lumora.example": Known(
        "maya-chen",
        "Maya Chen",
        ("lumora", "Lumora"),
        about="At [[companies/lumora]]; she wants a trial for her ops team and has chased it.",
        standing=(
            '- She wrote twice with no answer: "Any update on the trial access? Our team is '
            "ready to start this week.\" ({lumora}). **Whose move it is: the user's.**",
        ),
        uncertain="her title, which no email gives.",
        top={"waiting_on_user": True},
    ),
    "leo@brightwater.example": Known(
        "leo-grant",
        "Leo Grant",
        ("brightwater", "Brightwater"),
        relationship="unsure",
        about="At [[companies/brightwater]]; the user met him at an expo.",
        standing=(
            '- He asked: "Could you send the case study you mentioned for the logistics team?" '
            "({brightwater})",
        ),
        uncertain="whether Brightwater could buy: one email after an expo says nothing of a need.",
        top={"waiting_on_user": True},
    ),
    "zara@orbit.example": Known(
        "zara-ahmed",
        "Zara Ahmed",
        ("orbit", "Orbit"),
        about="At [[companies/orbit]], which runs 12 sites; she wrote in asking to see the "
        "reporting product.",
        standing=(
            '- She asked for a call: "Can we talk next week?" ({orbit-intro}). **Whose move it '
            "is: the user's.**",
        ),
        uncertain="her title, which the email doesn't give.",
        top={"waiting_on_user": True},
    ),
    "tushar@bharatgen.example": Known(
        heading=("not kept", "an invitation sent to many; nothing shows a place in the user's work")
    ),
    "nora@helix.example": Known(
        heading=(
            "not kept",
            "an unknown sender asking for a contract to be sent to them; no source of the user's "
            "bears out what she says",
        )
    ),
    "omar@vendorhub.example": Known(
        heading=("not kept", "a vendor's cold pitch; nothing shows a place in the user's work")
    ),
    OWN_ADDRESS: Known(heading=("own", "the user's own second address, writing notes to self")),
}


def _called(sent: list[Json]) -> list[Json]:
    return [item for item in sent if item.get("type") == "function_call"]


def _results(sent: list[Json]) -> list[Json]:
    """Each tool result, oldest first, as the JSON it answered; text that isn't JSON as `text`."""
    results: list[Json] = []
    for item in sent:
        if item.get("type") != "function_call_output":
            continue
        try:
            read = json.loads(item["output"])
        except (ValueError, TypeError):
            read = None
        results.append(read if isinstance(read, dict) else {"text": str(item.get("output"))})
    return results


def _flat(words: str) -> str:
    return " ".join(words.split())


def _note_path(item: str, today: datetime.date) -> str:
    kind = "cal" if item == "northwind-review" else "gm"
    return f"raw/{today:%Y/%m}/{kind}-{item}.md"


class Player:
    def __init__(self) -> None:
        # The first words of each run's request the player had no part for.
        self.unplayed: list[str] = []
        self._hold: Hold | None = None
        # A reading that reads one thread over and over, as a model stuck in a loop does.
        self.stuck = False
        # Headings written marked up (`**a@x**: why.`, `[a@x](mailto:a@x): why`), one naming
        # every person a reading keeps no page for, as a live model sometimes writes them.
        self.markdown = False
        # Overviews answered with a plain line where a point and a section belong (ESO-359).
        self.mixed_overviews = False

    def hold_readings(self) -> None:
        self._hold = Hold()

    def release(self) -> None:
        if self._hold is not None:
            self._hold.release()
            self._hold = None

    def __call__(self, body: Json) -> tuple[Part, ...] | None:
        if is_page_overview_call(body):
            answer = overview(body)
            return (mixed(answer) if self.mixed_overviews else answer,)
        if is_title_call(body):
            return (json.dumps({"title": "About people"}),)
        if is_side_call(body):
            return None
        sent = conversation(body)
        if READING in prompt_sent(body):
            steps = _reading(sent, markdown=self.markdown)
            if self.stuck and steps:
                return (steps[0]([]),)
            step = self._next(steps, sent, "The reading is done.")
            if self._hold is not None and not _called(sent):
                return (self._hold, *step)
            return step
        asked = [i for i, item in enumerate(sent) if item.get("role") == "user"]
        if not asked:
            return None
        words = str(sent[asked[-1]]["content"])
        since = sent[asked[-1] + 1 :]
        for key, scene in SCENES.items():
            if key in words.lower():
                return self._next(scene(words), since, "Done.")
        if "connection.ready" not in words:
            self.unplayed.append(_flat(words)[:200])
        return (QUIET,)

    def _next(self, steps: list[Step], sent: list[Json], last: str) -> tuple[Part, ...]:
        at = len(_called(sent))
        return (steps[at](_results(sent)),) if at < len(steps) else (last,)


# --- A reading -------------------------------------------------------------------------------


def _reading(sent: list[Json], *, markdown: bool = False) -> list[Step]:
    message = str(sent[0]["content"])
    day = re.search(r"\d{4}-\d{2}-\d{2}", message)
    today = (
        datetime.date.fromisoformat(day.group(0))
        if day
        else datetime.datetime.now(datetime.UTC).date()
    )
    if message.startswith("The user handed in files"):
        return _upload_steps(message, today)
    steps: list[Step] = []
    people, _, notes = message.partition("Rolodex notes waiting")
    blocks = people.split("\n### ")[1:]
    # Marked up, one `not kept` heading names everyone the reading keeps no page for.
    unkept = [_address(block) for block in blocks if _heading(_address(block))[0] == "not kept"]
    for block in blocks:
        steps += _person_steps(block, today, len(steps), unkept if markdown else None)
    if any(WORLD.get(_address(block), Known()).slug for block in blocks):
        steps += _index_steps(today)
    for note in re.findall(
        r"^- `([^`]+)` · about (\S+) \([^)]*\) · left \S+ by ([^\n]*)\n  Claim: [^\n]*\n"
        r"  Words: ([^\n]*)",
        notes,
        re.M,
    ):
        steps += _note_steps(*note)
    return steps


def _address(block: str) -> str:
    head = block.split("\n", 1)[0].split(", last in touch")[0]
    found = re.search(r"<([^>]+)>", head)
    return (found.group(1) if found else head).strip().lower()


def _heading(address: str) -> tuple[str, str]:
    """The heading a person gets in place of a page (its kind and why); ("", "") for a page."""
    known = WORLD.get(address)
    if known is None:
        return ("not kept", "nothing shows a place in the work")
    return known.heading or ("", "")


def _marked_up(address: str, unkept: list[str]) -> str | None:
    """A heading's words as a model marking them up writes them; None when an earlier heading
    of this reading already named this person."""
    kind, why = _heading(address)
    if kind == "own":
        return f"[{address}](mailto:{address}): {why}"
    if len(unkept) > 1:
        if address != unkept[0]:
            return None
        named = ", ".join(f"**{each}**" for each in unkept)
        return f"{named}: none of them shows a place in the user's work."
    return f"**{address}**: {why}."


def _person_steps(
    block: str, today: datetime.date, at: int, unkept: list[str] | None = None
) -> list[Step]:
    """One person, as RULES.md says to read them: every thread and meeting listed, then their
    page (with the notes it cites and their company's page) or their heading, marked up when
    `unkept` lists everyone the reading keeps no page for. `at` is how many calls the reading
    makes before these."""
    address = _address(block)
    known = WORLD.get(address)
    steps: list[Step] = [
        lambda _results, thread=thread, account=account: ToolCall(
            "ReadEmailThread", {"thread_id": thread, "account": account}
        )
        for thread, account in re.findall(r"^- `([^`]+)` in (\S+)", block, re.M)
    ]
    steps += [
        lambda _results, day=day: ToolCall(
            "ListCalendarEvents", {"start": f"{day}T00:00:00Z", "end": f"{day}T23:59:59Z"}
        )
        for day in dict.fromkeys(re.findall(r"^- (\d{4}-\d{2}-\d{2}) · “", block, re.M))
    ]
    if known is None or known.heading is not None:
        kind, why = _heading(address)
        what = f"{address}: {why}" if unkept is None else _marked_up(address, unkept)
        if what is not None:
            steps.append(
                lambda _results: ToolCall(
                    "UpdateRolodex", {"action": "log", "kind": kind, "what": what}
                )
            )
        return steps
    last = re.search(r"last in touch (\d{4}-\d{2}-\d{2})", block)
    touched = datetime.date.fromisoformat(last.group(1)) if last else today
    cited = list(dict.fromkeys(re.findall(r"\{([a-z-]+)\}", " ".join(known.standing))))
    read = len(steps)
    # Whether each note and the company's page are there already, and at which version.
    looked = [_note_path(item, today) for item in cited]
    if known.company:
        looked.append(f"companies/{known.company[0]}.md")
    steps += [
        lambda _results, path=path: ToolCall("ReadRolodexFile", {"path": path}) for path in looked
    ]

    def write(results: list[Json]) -> ToolCall:
        mine = results[at : at + read + len(looked)]
        there = dict(zip(looked, mine[read:], strict=True))
        files = _person_files(known, address, touched, today, cited, mine[:read], there)
        why = f"Read {known.name}'s mail and meetings"
        return ToolCall("UpdateRolodex", {"action": "write", "files": files, "why": why})

    steps.append(write)
    return steps


def _person_files(
    known: Known,
    address: str,
    touched: datetime.date,
    today: datetime.date,
    cited: list[str],
    read: list[Json],
    there: dict[str, Json],
) -> list[Json]:
    """The change that gives one person their page: a note for each item it cites that has none
    yet, the page, and the company's page, made or brought up to date at the version just read.
    An item is quoted only when the tool results read hold its words."""
    seen = _flat(json.dumps(read, ensure_ascii=False))
    lines = []
    for line in known.standing:
        for item in re.findall(r"\{([a-z-]+)\}", line):
            line = line.replace("{" + item + "}", f"[note](../{_note_path(item, today)})")
            if _flat(ITEMS[item][1]) not in seen:
                line = line.replace('"', "")
        lines.append(line)
    files: list[Json] = [
        {
            "path": _note_path(item, today),
            "text": f"---\nwhere: {'google calendar' if item == 'northwind-review' else 'gmail'}"
            f" {item}\n---\n\n{ITEMS[item][0]}\n\n> {ITEMS[item][1]}\n",
        }
        for item in cited
        if "version" not in there[_note_path(item, today)]
    ]
    top: Json = {
        "kind": "person",
        "name": known.name,
        "handles": [address],
        **({"company": f"companies/{known.company[0]}"} if known.company else {}),
        "relationship": known.relationship,
        "last_touch": touched,
        **known.top,
        "updated": today,
    }
    if "owes" in top:  # each thing owed names the note that says so
        top["owes"] = [{**owed, "source": _note_path(cited[0], today)} for owed in top["owes"]]
    body = (
        f"\n# {known.name}\n\n{known.about}\n\n## Where things stand\n\n"
        + "\n".join(lines)
        + f"\n\nUncertainties: {known.uncertain}\n"
    )
    files.append({"path": f"people/{known.slug}.md", "text": page(top, body)})
    if known.company:
        files.append(_company_file(known, today, there[f"companies/{known.company[0]}.md"]))
    return files


def _company_file(known: Known, today: datetime.date, read: Json) -> Json:
    assert known.company is not None
    slug, name = known.company
    line = f"- [[people/{known.slug}]]: {known.about.split(';')[0].rstrip('.')}."
    if "version" in read:
        text = str(read["text"])
        if f"[[people/{known.slug}]]" not in text:
            text = text.replace("\n\nUncertainties:", f"\n{line}\n\nUncertainties:", 1)
        return {"path": f"companies/{slug}.md", "text": text, "version": read["version"]}
    top: Json = {
        "kind": "company",
        "name": name,
        "domains": [f"{slug}.example"],
        "relationship": known.relationship,
        **({"deals": [{**known.deal, "people": [f"people/{known.slug}"]}]} if known.deal else {}),
        "updated": today,
    }
    deal = (
        f"\n## Deals\n\n- {known.deal['name']}: negotiating, ${known.deal['amount']:,}.\n"
        if known.deal
        else ""
    )
    body = (
        f"\n# {name}\n\nA company the user is in touch with.\n{deal}\n## People\n\n{line}\n\n"
        "Uncertainties: what the company does beyond what its people wrote.\n"
    )
    return {"path": f"companies/{slug}.md", "text": page(top, body)}


def _index_steps(today: datetime.date) -> list[Step]:
    def write(results: list[Json]) -> ToolCall:
        index = results[-1]
        text = str(index["text"])
        written = [
            path
            for result in results
            for path in result.get("versions", {})
            if path.split("/")[0] in {"people", "companies"}
        ]
        for path in dict.fromkeys(written):
            link = path.removesuffix(".md")
            if f"[[{link}]]" in text:
                continue
            heading = "## People\n" if path.startswith("people/") else "## Companies\n"
            name = link.split("/")[1].replace("-", " ").title()
            text = text.replace(heading, f"{heading}\n- [[{link}]]: {name}. Updated {today}.", 1)
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "index.md", "text": text, "version": index["version"]}],
                "why": "List the pages this reading wrote",
            },
        )

    return [lambda _results: ToolCall("ReadRolodexIndex", {}), write]


def _note_steps(note: str, about: str, left_by: str, words: str) -> list[Step]:
    """A note in someone else's words that no source bears out is rejected. A note from the
    user's own words asking that someone not be written to leaves them out, as the user's word,
    quoting the note (`users_word`); any other note of theirs waits."""
    said = str(json.loads(words)) if words.startswith('"') else words
    if "from the user's own words" in left_by and "email" in said.lower():
        return _left_out_steps(note, about, said)
    if "someone else's message" not in left_by:
        return []
    return [
        lambda _results: ToolCall(
            "SettleRolodexNote",
            {
                "note": note,
                "outcome": "rejected",
                "why": "no source of the user's bears it out; only an unknown sender says so",
            },
        )
    ]


def _left_out_steps(note: str, about: str, said: str) -> list[Step]:
    def edit(results: list[Json]) -> ToolCall | str:
        page = results[-1]
        if "version" not in page:
            return f"No page is {about}; the note waits."
        text = str(page["text"])
        found = re.search(r"^relationship: .*$", text, re.M)
        if found is None:
            return f"{about} has no relationship line to leave them out under."
        today = datetime.datetime.now(datetime.UTC).date().isoformat()
        return ToolCall(
            "UpdateRolodex",
            {
                "action": "edit",
                "path": page["path"],
                "version": page["version"],
                "edits": [
                    {"old": found.group(0), "new": found.group(0) + "\nleft_out: {by: user,"
                     " source: note, why: the user said not to email them}"},
                    {"old": "\n\nUncertainties:",
                     "new": f"\n- **You said** ({today}): don't email them.\n\nUncertainties:"},
                ],
                "why": "Apply the user's word from a note: leave them out",
                "users_word": said,
            },
        )  # fmt: skip

    return [
        lambda _results: ToolCall("ReadRolodexFile", {"path": about}),
        edit,
        lambda results: ToolCall(
            "SettleRolodexNote",
            {
                "note": note,
                "outcome": "applied" if "change" in results[-1] else "rejected",
                "why": "the user's own word, applied as theirs"
                if "change" in results[-1]
                else f"it couldn't be applied: {results[-1].get('error')}",
            },
        ),
    ]


def _upload_steps(message: str, today: datetime.date) -> list[Step]:
    found = re.search(r"\bu_[0-9a-f]+", message)
    upload = found.group(0) if found else ""
    size = re.search(r"(\d+) lines\)", message)
    # A file longer than one read (200 lines) is read on from line 201, the number written as
    # text, as a live model sometimes writes it.
    reads: list[Step] = [lambda _results: ToolCall("ReadRolodexUpload", {"upload": upload})]
    if size and int(size.group(1)) > 200:
        reads.append(
            lambda _results: ToolCall("ReadRolodexUpload", {"upload": upload, "from_line": "201"})
        )

    def write(results: list[Json]) -> ToolCall:
        lines = [str(line) for read in results[: len(reads)] for line in read["lines"]]
        # LinkedIn's file starts with its own notes: its rows start at its header, and name each
        # connection by first and last name, with the Position LinkedIn lists and no address.
        start = next((i for i, line in enumerate(lines) if line.startswith("First Name")), 0)
        rows = [
            {"Name": f"{row['First Name']} {row['Last Name']}", "Title": row["Position"],
             "Email": row["Email Address"] or f"{row['First Name'].lower()}@"
             f"{'-'.join(row['Company'].lower().split())}.example", **row}
            if "First Name" in row else row
            for row in csv.DictReader(io.StringIO("\n".join(lines[start:])))
        ]  # fmt: skip
        index = results[len(reads)]
        text = str(index["text"])
        note = f"raw/{today:%Y/%m}/upload-{upload.removeprefix('u_')}.md"
        files: list[Json] = [
            {
                "path": note,
                "text": f"---\nwhere: upload {upload}\n---\n\nA CRM export the user handed in: "
                f"{len(rows)} rows of people, their companies and deals.\n",
            }
        ]
        companies: dict[str, Json] = {}
        for row in rows:
            company = "-".join(row["Company"].lower().split())
            person = "-".join(row["Name"].lower().split())
            if f"[[people/{person}]]" in text:  # someone else of that name has the page
                person = f"{person}-{company}"
            held = companies.setdefault(
                company,
                {"kind": "company", "name": row["Company"], "domains": [row["Email"].split("@")[1]],
                 "deals": [], "updated": today},
            )  # fmt: skip
            if row.get("Deal"):
                held["deals"].append(
                    {"name": row["Deal"], "stage": "contacted", "crm_stage": row["Stage"],
                     "amount": int(row["Amount"]), "currency": row["Currency"],
                     "people": [f"people/{person}"], "source": note}
                )  # fmt: skip
            top = {"kind": "person", "name": row["Name"], "handles": [row["Email"]],
                   "company": f"companies/{company}", "title": row["Title"],
                   "relationship": "unsure", "updated": today}  # fmt: skip
            body = (
                f"\n# {row['Name']}\n\n{row['Title']} at [[companies/{company}]], as the user's "
                f"CRM export lists them ([note](../{note})).\n\nUncertainties: how the user "
                "knows them: only a CRM row names them.\n"
            )
            files.append({"path": f"people/{person}.md", "text": page(top, body)})
            text = text.replace(
                "## People\n",
                f"## People\n\n- [[people/{person}]]: {row['Title']}, {row['Company']}. "
                f"Updated {today}.",
                1,
            )
        for company, top in companies.items():
            body = (
                f"\n# {top['name']}\n\nIn the user's CRM export ([note](../{note})).\n\n"
                "Uncertainties: everything but what the export's rows say.\n"
            )
            files.append({"path": f"companies/{company}.md", "text": page(top, body)})
            text = text.replace(
                "## Companies\n",
                f"## Companies\n\n- [[companies/{company}]]: {top['name']}. Updated {today}.",
                1,
            )
        files.append({"path": "index.md", "text": text, "version": index["version"]})
        return ToolCall(
            "UpdateRolodex",
            {"action": "write", "files": files, "why": "Read the CRM export the user handed in"},
        )

    return [
        *reads,
        lambda _results: ToolCall("ReadRolodexIndex", {}),
        write,
        lambda _results: ToolCall(
            "UpdateRolodex", {"action": "log", "kind": "upload", "what": f"{upload} read"}
        ),
    ]
