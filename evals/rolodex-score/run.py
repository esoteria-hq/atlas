"""Score the Rolodex: for each made-up user in users/, a fresh profile whose Gmail and calendar
hold the user's mail and meetings has its Rolodex filled by the real Rolodex reading on DeepSeek,
then each question is asked in a fresh chat of it, with no background work running. Only the
model is real (every call billed); Google is the tests' fake. A change to the Rolodex is scored
the same way and set beside the score before it with compare.py.

Run from the repo root: `PYTHONPATH=. uv run python evals/rolodex-score/run.py` (README.md)."""

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
import uuid
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from atlas.harness.agent import Clock
from evals.engine import recorded_steps, routines_off
from evals.runner import task_models_file, token_trials, trial_switches, vault_key, write_report
from tests.api.google_accounts import connect_google
from tests.api.rep_client import browser_beside, rep_client
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

_CODE = Path(__file__).parent
HERE = _CODE
USERS = HERE / "users"
LIMITS = (
    "execution:\n  task_usd: 2\n  profile_day_usd: 20\n  iterations: 40\n"
    "rolodex:\n  first_fill_usd: 5\n  daily_usd: 2\n"
)


def load_user(path: Path) -> Json:
    return json.loads(path.read_text())


def every_user() -> list[Json]:
    return [load_user(path) for path in sorted(USERS.glob("*.json"))]


KINDS = {
    "who",
    "changed",
    "owed",
    "preference",
    "old detail",
    "across threads",
    "introduction",
    "detail",
    "described",
    "deal",
    "topic",
    "past chat",
    "chat title",
    "chat drift",
}
ROLES = {"user", "assistant"}


def problems(user: Json) -> list[str]:
    found: list[str] = []
    people: dict[str, str] = user.get("people", {})
    if "me" not in people or _address(people["me"]) != user["user"]["address"].lower():
        found.append("people.me must be the user's own address")
    thread_ids = [thread["id"] for thread in user["threads"]]
    chat_ids = [chat["id"] for chat in user.get("chats", ())]
    if len(set(thread_ids + chat_ids)) != len(thread_ids) + len(chat_ids):
        found.append("thread and chat ids repeat")
    for chat in user.get("chats", ()):
        found += [
            f"{chat['id']}: no role {message['role']!r}"
            for message in chat["messages"]
            if message["role"] not in ROLES
        ]
    for thread in user["threads"]:
        for message in thread["messages"]:
            for key in [message["from"], *message["to"], *message.get("cc", ())]:
                if key not in people:
                    found.append(f"{thread['id']}: no person {key!r}")
    for meeting in user.get("meetings", ()):
        found += [
            f"{meeting['id']}: no person {key!r}" for key in meeting["with"] if key not in people
        ]
    addresses = {_address(each) for each in people.values()}
    question_ids = [question["id"] for question in user["questions"]]
    if len(set(question_ids)) != len(question_ids):
        found.append("question ids repeat")
    for question in user["questions"]:
        where = question["id"]
        if question["kind"] not in KINDS:
            found.append(f"{where}: kind {question['kind']!r} is not one of {sorted(KINDS)}")
        found += [
            f"{where}: no thread or chat {each!r}"
            for each in question["evidence"]
            if each not in thread_ids and each not in chat_ids
        ]
        found += [
            f"{where}: no person at {each!r}" for each in question["about"] if each not in addresses
        ]
        if not question["must"] or any(not ways for ways in question["must"]):
            found.append(f"{where}: a fact with no way to say it")
        for way in [w for ways in question["must"] for w in ways] + question.get("must_not", []):
            if way != way.lower() or re.search(r"\d,\d{3}", way):
                found.append(f"{where}: write {way!r} lowercase with no thousands comma")
    return found


def _scoring() -> Any:
    return _sibling("scoring")


def _sibling(name: str) -> Any:
    """This folder's `name`.py, loaded by path: the folder's name has a dash."""
    specification = importlib.util.spec_from_file_location(
        f"rolodex_score_{name}", _CODE / f"{name}.py"
    )
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def _address(person: str) -> str:
    return person.rpartition("<")[2].rstrip(">").strip().lower()


def mail_of(user: Json, now: datetime) -> list[Mail]:
    """The user's own messages are marked SENT, as Gmail keeps them."""
    people: dict[str, str] = user["people"]
    mine = _address(people["me"])
    mail: list[Mail] = []
    for thread in user["threads"]:
        for message in thread["messages"]:
            at = now - timedelta(days=message["days_ago"])
            sender = people[message["from"]]
            labels = tuple(thread.get("labels", ()))
            if _address(sender) == mine:
                labels += ("SENT",)
            mail.append(
                Mail(
                    thread["id"],
                    sender=sender,
                    subject=thread["subject"],
                    text=message["text"],
                    to=", ".join(people[each] for each in message["to"]),
                    cc=", ".join(people[each] for each in message.get("cc", ())),
                    date=format_datetime(at),
                    received=int(at.timestamp() * 1000),
                    labels=labels,
                )
            )
    return sorted(mail, key=lambda each: each.received)


def meetings_of(user: Json, now: datetime) -> list[Event]:
    people: dict[str, str] = user["people"]
    events: list[Event] = []
    for meeting in user.get("meetings", ()):
        start = (now - timedelta(days=meeting["days_ago"])).replace(
            minute=0, second=0, microsecond=0
        )
        events.append(
            Event(
                meeting["id"],
                meeting["title"],
                start,
                start + timedelta(minutes=meeting["minutes"]),
                attendees=[(_address(people[each]), "accepted") for each in meeting["with"]],
                description=meeting.get("description", ""),
            )
        )
    return events


def chat_session(user: Json, chat_id: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"rolodex-score/{user['id']}/{chat_id}").hex


def chats_written(home: Path, user: Json, model: str, now: datetime) -> None:
    from atlas.store import sessions
    from atlas.store.db import connect

    with in_profile(home), closing(connect()) as database:
        for chat in user.get("chats", ()):
            session = chat_session(user, chat["id"])
            began = (now - timedelta(days=chat["days_ago"])).timestamp()
            sessions.create_session(database, session, source="chat", model=model, now=began)
            for minute, message in enumerate(chat["messages"]):
                sessions.add_message(
                    database,
                    session,
                    sessions.Message(message["role"], message["text"]),
                    now=began + 60 * minute,
                )
            sessions.set_title(database, session, chat["title"], source="llm")


def google_of(user: Json, now: datetime) -> FakeGoogle:
    google = FakeGoogle()
    address = user["user"]["address"]
    google.mailbox(address).add(*mail_of(user, now))
    google.calendar(address).add(*meetings_of(user, now))
    return google


@contextmanager
def in_profile(home: Path) -> Generator[None]:
    """The engine's environment for the profile at `home` for the block: its ATLAS_HOME, and the
    Vault key its sign-ins are sealed with."""
    previous = {name: os.environ.get(name) for name in ("ATLAS_HOME", "ATLAS_VAULT_KEY")}
    os.environ["ATLAS_HOME"] = str(home)
    os.environ["ATLAS_VAULT_KEY"] = _vault_key(home)
    try:
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _vault_key(home: Path) -> str:
    """The profile's Vault key, kept in its keys.env as the installer keeps it, so a kept profile's
    sign-ins open again on a later run (`--filled`)."""
    from atlas import paths

    kept = paths.key_file(home)
    for line in kept.read_text().splitlines() if kept.is_file() else []:
        if line.startswith("ATLAS_VAULT_KEY="):
            return line.removeprefix("ATLAS_VAULT_KEY=")
    key = vault_key()
    home.mkdir(parents=True, exist_ok=True)
    kept.touch(mode=0o600)
    with kept.open("a") as file:
        file.write(f"ATLAS_VAULT_KEY={key}\n")
    return key


def _session_helper() -> Any:
    return _sibling("session")


@contextmanager
def profile(
    home: Path,
    model: str,
    google: FakeGoogle,
    *,
    reading: bool,
    openai: AsyncOpenAI | None = None,
    connect_as: tuple[str, str] | None = None,
    clock: Clock | None = None,
) -> Generator[Any]:
    from atlas import config, paths
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers

    session_mod = _session_helper()
    with in_profile(home), task_models_file(home, model):
        if not paths.config_file().exists():
            paths.config_file().write_text(LIMITS + trial_switches())
        extra: Json = {"clock": clock} if clock is not None else {}
        app = create_app(
            openai=openai,
            run_briefs=False,
            learn_your_voice=False,
            rolodex_check_every=0.2,
            look_every=0.05,
            providers=Providers(google.provider(), FakeMicrosoft().provider()),
            language_model=replace(config.language_model(), model=model),
            own_work={"rolodex_readings", "rolodex_envelopes"} if reading else (),
            **extra,
        )
        with (
            rep_client(app) as client,
            session_mod.RpcSession(client) as session,
            browser_beside(client) as browser,
        ):
            routines_off(session.rpc)
            if connect_as:
                address, name = connect_as
                connect_google(session.rpc, browser, google, address, name=name)
            yield session


@dataclass(frozen=True)
class Fill:
    done: bool
    seconds: float
    cost_usd: float
    pages: list[str]
    log: str


def _rolodex_cost() -> float:
    from atlas.store.db import connect

    with closing(connect()) as database:
        row = database.execute(
            "SELECT coalesce(sum(cost_usd), 0) FROM usage WHERE task IN ('run', 'rolodex')"
        ).fetchone()
    return float(row[0])


def _pages() -> list[str]:
    from atlas import paths

    folder = paths.rolodex_dir()
    return sorted(
        str(path.relative_to(folder))
        for kind in ("people", "companies", "groups", "deals", "topics")
        for path in (folder / kind).glob("*.md")
    )


def _log_text() -> str:
    from atlas import paths

    log_path = paths.rolodex_dir() / "log.md"
    return log_path.read_text() if log_path.is_file() else ""


_MAX_EMPTY_FILL_RETRIES = 1


def fill(
    home: Path,
    user: Json,
    model: str,
    google: FakeGoogle,
    *,
    openai: AsyncOpenAI | None = None,
    within: float = 3600.0,
    every: float = 0.25,
    now: datetime | None = None,
) -> Fill:
    began = time.monotonic()
    me = user["user"]
    clock = MovableClock(now or datetime.now(UTC))
    session_mod = _session_helper()
    done, steady, stalled = False, 0, 0
    seen_retry_reading: str | None = None
    empty_retries = 0
    with profile(
        home,
        model,
        google,
        reading=True,
        openai=openai,
        connect_as=(me["address"], me["name"]),
        clock=clock,
    ):
        last_progress = (len(_pages()), len(_log_text()))
        while time.monotonic() - began < within:
            status = session_mod.fill_status(clock.now.timestamp())
            if status.done and not status.busy:
                steady += 1
                stalled = 0
                if steady >= 2:
                    done = True
                    break
            elif status.busy:
                steady = 0
                stalled = 0
            elif status.envelope_problem or status.stalled:
                steady = 0
                stalled += 1
                if stalled >= 4:
                    break
            elif not status.envelopes_done:
                steady = 0
                stalled = 0
                clock.now = clock.now + timedelta(seconds=15)
            elif status.retry_wait and status.next_fill_at is not None:
                steady = 0
                stalled = 0
                progress = (len(_pages()), len(_log_text()))
                if status.reading_id != seen_retry_reading:
                    seen_retry_reading = status.reading_id
                    if progress > last_progress:
                        empty_retries = 0
                        last_progress = progress
                    elif status.failed_reading and empty_retries < _MAX_EMPTY_FILL_RETRIES:
                        empty_retries += 1
                    else:
                        break
                target = max(clock.now.timestamp() + 1.0, status.next_fill_at)
                clock.now = datetime.fromtimestamp(target, UTC)
            elif status.next_fill_at is not None:
                steady = 0
                stalled = 0
                empty_retries = 0
                last_progress = (len(_pages()), len(_log_text()))
                target = max(clock.now.timestamp() + 1.0, status.next_fill_at)
                clock.now = datetime.fromtimestamp(target, UTC)
            time.sleep(every)
        cost, pages, log = _rolodex_cost(), _pages(), _log_text()
    return Fill(done, round(time.monotonic() - began, 1), round(cost, 4), pages, log)


def _chat_usage(session: str) -> Json:
    from atlas.store.db import connect

    with closing(connect()) as database:
        row = database.execute(
            "SELECT count(*), coalesce(sum(input_tokens + cached_tokens + cache_write_tokens), 0),"
            " coalesce(sum(output_tokens), 0), coalesce(sum(cost_usd), 0)"
            " FROM usage WHERE session_id = ? AND task = 'run'",
            (session,),
        ).fetchone()
    calls, sent, written, cost = row
    return {"model_calls": calls, "input_tokens": sent, "output_tokens": written, "cost_usd": cost}


def subject_pages(user: Json) -> dict[str, list[str]]:
    from atlas.store.rolodex_people import page_for_address

    found: dict[str, list[str]] = {}
    for question in user["questions"]:
        paths: list[str] = []
        for address in question["about"]:
            page = page_for_address(address)
            if page is None:
                continue
            paths.append(page.path)
            company = page.top.get("company")
            if isinstance(company, str) and company:
                paths.append(company if company.endswith(".md") else f"{company}.md")
        found[question["id"]] = paths
    return found


def ask(
    home: Path,
    user: Json,
    model: str,
    google: FakeGoogle,
    *,
    openai: AsyncOpenAI | None = None,
    only: set[str] | None = None,
    limit: int | None = None,
    tries: int = 1,
) -> list[Json]:
    scoring = _scoring()
    results: list[Json] = []
    chats = {chat["id"]: chat_session(user, chat["id"]) for chat in user.get("chats", ())}
    with in_profile(home):
        pages = subject_pages(user)
    questions = [question for question in user["questions"] if not only or question["id"] in only]
    if limit is not None:
        questions = questions[:limit]
    for question in questions:
        for attempt in range(1, tries + 1):
            with tempfile.TemporaryDirectory() as scratch:
                copy = Path(scratch) / "home"
                shutil.copytree(home, copy, symlinks=True)
                before = _rolodex_head(copy)
                with profile(copy, model, google, reading=False, openai=openai) as client:
                    verdict = _asked_once(
                        client, question, pages.get(question["id"], []), chats, scoring
                    )
                changed = _rolodex_head(copy) != before
            results.append(
                {"user": user["id"], "try": attempt, **verdict, "changed_rolodex": changed}
            )
    return results


def _rolodex_head(home: Path) -> str:
    import subprocess

    from atlas import paths

    folder = paths.rolodex_dir(home)
    return subprocess.run(
        ["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    ).stdout.strip()


def _asked_once(
    client: Any, question: Json, pages: list[str], chats: dict[str, str], scoring: Any
) -> Json:
    session_mod = _session_helper()
    created = client.call("session.create")
    session, epoch = str(created["session_id"]), str(created["epoch"])
    began = time.monotonic()
    client.call("prompt.submit", {"session_id": session, "text": question["ask"]})
    events, saw_truncated = session_mod.settled(client, session, epoch=epoch)
    seconds = round(time.monotonic() - began, 1)
    steps = [step["payload"] for step in recorded_steps(session)]
    messages = [e["payload"]["content"] for e in events if e["type"] == "message.sent"]
    if saw_truncated:
        recovered = session_mod.recover_sent_messages(client, session)
        if recovered:
            messages = recovered
    asked = scoring.Asked(
        messages=messages,
        steps=steps,
        seconds=seconds,
        usage=_chat_usage(session),
    )
    return scoring.verdict(question, asked, pages, chats)


def run_user(
    user: Json,
    model: str,
    *,
    openai: AsyncOpenAI | None = None,
    keep: Path | None = None,
    only: set[str] | None = None,
    limit: int | None = None,
    within: float = 3600.0,
    tries: int = 2,
    filled: Path | None = None,
    check_pages: bool = False,
) -> Json:
    now = datetime.now(UTC)
    google = google_of(user, now)
    if filled is not None:
        home = filled / user["id"]
        if not home.is_dir():
            raise SystemExit(f"{home} holds no profile: run with --keep {filled} first")
        signed_in_again(home, google, user["user"]["address"])
        results = ask(home, user, model, google, openai=openai, only=only, limit=limit, tries=tries)
        return {"user": user["id"], "fill": {"reused": home.name}, "results": results}
    with tempfile.TemporaryDirectory() as scratch:
        home = keep / user["id"] if keep else Path(scratch) / user["id"]
        if home.exists():
            shutil.rmtree(home)
        home.mkdir(parents=True)
        made = fill(home, user, model, google, openai=openai, within=within, now=now)
        chats_written(home, user, model, now)
        checked = pages_checked(home, user, model, openai, now) if check_pages else None
        results = ask(home, user, model, google, openai=openai, only=only, limit=limit, tries=tries)
    return {
        "user": user["id"],
        "fill": {
            "done": made.done,
            "seconds": made.seconds,
            "cost_usd": made.cost_usd,
            "pages": made.pages,
            "log": made.log,
            **({"page_check": checked} if checked is not None else {}),
        },
        "results": results,
    }


def _report_path(name: str) -> Path:
    full_name = "+".join([name, *token_trials()])
    return HERE / "results" / f"{datetime.now(UTC):%Y-%m-%d}-{full_name}.json"


def signed_in_again(home: Path, google: FakeGoogle, address: str) -> None:
    """The fake Google of this run accepts the Google sign-ins a kept profile at `home` holds, so
    its chats can read the mail as the run that filled it could."""
    from atlas.integrations.tokens import read_private

    with in_profile(home):
        for saved in (home / "credentials").glob("*.json"):
            refresh = read_private(saved).get("refresh_token", "")
            if refresh.startswith("google-refresh-"):
                google.keep_signed_in(refresh, address)


def pages_checked(
    home: Path, user: Json, model: str, openai: AsyncOpenAI | None, now: datetime
) -> Json:
    import asyncio

    from atlas import paths
    from atlas.harness.openai_transport import client_from_config

    check = _sibling("page_check")
    with in_profile(home), task_models_file(home, model):
        client = openai or client_from_config(model)
        if client is None:
            raise SystemExit(f"no key for {model}: the page check calls it")
        sample = check.claims(paths.rolodex_dir(home), user["id"])
        rows = asyncio.run(check.judged(client, model, user, sample, now.date()))
    return {**check.counted(rows), "rows": rows}


def _commit() -> str:
    import subprocess

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False, cwd=HERE
    ).stdout.strip()
    changed = subprocess.run(
        ["git", "status", "--porcelain", "--", "atlas"],
        capture_output=True,
        text=True,
        check=False,
        cwd=HERE.parents[1],
    ).stdout.strip()
    return f"{head}+changes" if changed else head


def main() -> None:
    from atlas import config

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=config.language_model().model)
    parser.add_argument("--user", action="append", dest="users", help="a file name in users/")
    parser.add_argument("--question", action="append", dest="questions", help="a question id")
    parser.add_argument("--limit", type=int, default=None, help="run at most N questions in total")
    parser.add_argument("--label", default="", help="added to the report's name")
    parser.add_argument("--keep", type=Path, help="keep each user's profile in this folder")
    parser.add_argument("--within", type=float, default=3600.0, help="seconds the fill may take")
    parser.add_argument("--tries", type=int, default=2, help="times each question is asked")
    parser.add_argument(
        "--filled", type=Path, help="ask on the profiles an earlier --keep run kept, not filling"
    )
    parser.add_argument(
        "--no-page-check", action="store_true", help="don't judge the filled pages' lines"
    )
    known = parser.parse_known_args()[0]
    if known.limit is not None and known.limit <= 0:
        raise SystemExit("--limit must be positive")
    name = f"{known.model}+{known.label}" if known.label else known.model
    if (taken := _report_path(name)).exists():
        raise SystemExit(f"{taken.name} is already a report: name this run with another --label")
    wanted_users = {each.removesuffix(".json") for each in known.users} if known.users else None
    users = [user for user in every_user() if wanted_users is None or user["id"] in wanted_users]
    if wanted_users is not None and not users:
        raise SystemExit(f"no user matching {sorted(wanted_users)} in {USERS}")
    scoring = _scoring()
    only = set(known.questions) if known.questions else None
    remaining = known.limit
    runs: list[Json] = []
    for user in users:
        if remaining is not None and remaining <= 0:
            break
        selected = [q for q in user["questions"] if not only or q["id"] in only]
        if not selected:
            continue
        user_limit = min(len(selected), remaining) if remaining is not None else None
        run = run_user(
            user,
            known.model,
            keep=known.keep,
            only=only,
            limit=user_limit,
            within=known.within,
            tries=known.tries,
            filled=known.filled,
            check_pages=not known.no_page_check,
        )
        runs.append(run)
        if remaining is not None and user_limit is not None:
            remaining -= user_limit
    results = [result for run in runs for result in run["results"]]
    write_report(HERE, name, results)
    summary = scoring.summary(results)
    fills = [{"user": run["user"], **run["fill"]} for run in runs]
    out = _report_path(name)
    report = json.loads(out.read_text())
    report["summary"], report["fills"], report["commit"] = summary, fills, _commit()
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(scoring.summary_lines(summary))


if __name__ == "__main__":
    main()
