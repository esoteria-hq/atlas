"""TypeSafe's System One API, through which Jev answers typed questions about one state in a single
call: a yes/no question (a Noul) as the probability of yes, a Choice as the option picked with its
probabilities (docs.typesafe.ai, "System One"). It writes no text. The server's key is
`TYPESAFE_API_KEY`; without one there is no client and nothing is asked."""

from dataclasses import dataclass
from typing import Any, Protocol, cast

import httpx

from atlas import config

KEY_NAME = "TYPESAFE_API_KEY"
_ADDRESS = "https://api.typesafe.ai/v1/systemone"


@dataclass(frozen=True)
class Noul:
    """A yes/no question; its answer is the probability of yes."""

    instructions: str


@dataclass(frozen=True)
class Choice:
    """One option of several; `criteria` names each option and says what it means."""

    instructions: str
    criteria: dict[str, str]


type Question = Noul | Choice


@dataclass(frozen=True)
class Answers:
    """Each Noul's probability of yes and each Choice's pick, by question name, and the model that
    answered."""

    yes: dict[str, float]
    picked: dict[str, str]
    model: str


class Decider(Protocol):
    async def decide(
        self, model: str, state: str, questions: dict[str, Question], *, within: float
    ) -> Answers: ...


class TypeSafe:
    """The client: one POST per decision, failing (httpx errors, ValueError), never guessing."""

    def __init__(self, key: str, http: httpx.AsyncClient | None = None) -> None:
        self._key, self._http = key, http

    async def decide(
        self, model: str, state: str, questions: dict[str, Question], *, within: float
    ) -> Answers:
        body = {"model": model, "state": state, "questions": _questions(questions)}
        headers = {"Authorization": f"Bearer {self._key}"}
        if self._http is not None:
            response = await self._http.post(_ADDRESS, json=body, headers=headers, timeout=within)
        else:
            async with httpx.AsyncClient() as http:
                response = await http.post(_ADDRESS, json=body, headers=headers, timeout=within)
        response.raise_for_status()
        return answers_of(response.json(), questions)


def answers_of(reply: object, questions: dict[str, Question]) -> Answers:
    """The reply's answers, ValueError when one asked for is missing or out of shape."""
    if not isinstance(reply, dict):
        raise ValueError("TypeSafe answered something other than an object.")
    found = cast(dict[str, Any], reply).get("answers")
    if not isinstance(found, dict):
        raise ValueError("TypeSafe's answer has no answers.")
    answered = cast(dict[str, Any], found)
    yes: dict[str, float] = {}
    picked: dict[str, str] = {}
    for name, question in questions.items():
        answer = answered.get(name)
        if not isinstance(answer, dict):
            raise ValueError(f"TypeSafe gave no answer to {name}.")
        fields = cast(dict[str, Any], answer)
        if isinstance(question, Noul):
            value = fields.get("noul")
            if not isinstance(value, int | float) or not 0 <= value <= 1:
                raise ValueError(f"TypeSafe's {name} isn't a probability.")
            yes[name] = float(value)
        else:
            value = fields.get("choice")
            if value not in question.criteria:
                raise ValueError(f"TypeSafe picked no option of {name}.")
            picked[name] = str(value)
    return Answers(yes, picked, str(cast(dict[str, Any], reply).get("model", "")))


def _questions(questions: dict[str, Question]) -> dict[str, object]:
    return {
        name: {"type": "noul", "instructions": question.instructions}
        if isinstance(question, Noul)
        else {
            "type": "choice",
            "instructions": question.instructions,
            "criteria": question.criteria,
        }
        for name, question in questions.items()
    }


def typesafe_from_config() -> TypeSafe | None:
    """The client with the server's key; None without one."""
    key = config.secret(KEY_NAME)
    return TypeSafe(key) if key else None
