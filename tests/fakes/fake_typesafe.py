"""A stand-in for TypeSafe's Jev, the Decision model: answers every yes/no question with the
probability a test sets (0 by default), only for a state holding the words it `needs` when a test
sets them, or, `by_words`, the scores of the first words the state holds; picks "none" for a
Choice, records each state it was asked about, and fails when told to."""

from dataclasses import dataclass, field

from atlas.integrations.typesafe import Answers, Noul, Question


@dataclass
class FakeTypeSafe:
    yes: dict[str, float] = field(default_factory=dict[str, float])
    states: list[str] = field(default_factory=list[str])
    asked: list[dict[str, Question]] = field(default_factory=list[dict[str, Question]])
    fails: bool = False
    item: str = "none"
    needs: str = ""
    by_words: dict[str, dict[str, float]] = field(default_factory=dict[str, dict[str, float]])

    async def decide(
        self, model: str, state: str, questions: dict[str, Question], *, within: float
    ) -> Answers:
        self.states.append(state)
        self.asked.append(questions)
        if self.fails:
            raise TimeoutError("The Decision model took too long.")
        yes = next(
            (scores for words, scores in self.by_words.items() if words in state),
            self.yes if self.needs in state else {},
        )
        return Answers(
            {name: yes.get(name, 0.0) for name, q in questions.items() if isinstance(q, Noul)},
            {name: self.item for name, q in questions.items() if not isinstance(q, Noul)},
            "jev-fake",
        )
