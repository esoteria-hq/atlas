"""People as Atlas finds them in any provider's contacts and directory."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Contact:
    name: str
    emails: list[str]
    phones: list[str]
    organization: str
    title: str
    # contacts, emailed (someone the account wrote to) or directory.
    source: str


@dataclass(frozen=True)
class PeopleFound:
    """The people a search found in one account, and each of its sources that refused, in plain
    words, while the others answered."""

    contacts: list[Contact]
    problems: list[str] = field(default_factory=list[str])
