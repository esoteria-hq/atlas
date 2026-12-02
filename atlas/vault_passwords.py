"""Passwords the Vault makes at a sign-up where the user lets Atlas pick: the page's password rules
as the model reads them off the page (`PasswordRules`), and a strong password that follows them
(`generated_password`), drawn from the operating system's secure random source, never shorter
than `SHORTEST`. Atlas never makes
one up, and the model never sees one (.scratch/cloud-computer-grok/spec.md, The Vault). A leaf the
vault tools and the wire contracts share."""

import secrets
import string
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

type CharacterClass = Literal["lowercase", "uppercase", "digits", "symbols"]

_CLASSES: dict[CharacterClass, str] = {
    "lowercase": string.ascii_lowercase,
    "uppercase": string.ascii_uppercase,
    "digits": string.digits,
    # Symbols nearly every sign-up takes; a page that names its own replaces them (`symbols`).
    "symbols": "!#$%*+-=?@^_",
}
# How long a password is when the page's rules allow it: long enough to be strong anywhere.
_STRONG = 20
_LONGEST = 128
# The fewest characters the Vault ever makes, Grok Bot's floor (`SAND_PASSWORD_LENGTH`): a page
# taking fewer gets the user's own password through the Secure Form instead.
SHORTEST = 8


class PasswordRulesBroken(ValueError):
    """The rules contradict each other, so no password can follow them; the message says how."""


class PasswordRules(BaseModel):
    """The sign-up page's password rules, read off its 'Password rules' text. Leave out what the
    page doesn't say."""

    model_config = ConfigDict(extra="forbid")

    min_length: Annotated[
        int | None, Field(ge=1, le=_LONGEST, description="The fewest characters the page takes.")
    ] = None
    max_length: Annotated[
        int | None, Field(ge=1, le=_LONGEST, description="The most characters the page takes.")
    ] = None
    required: Annotated[
        list[CharacterClass],
        Field(description="The kinds of character the password must hold at least one of."),
    ] = []
    forbidden: Annotated[
        list[CharacterClass],
        Field(description="The kinds of character the page doesn't allow at all."),
    ] = []
    symbols: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=64,
            description="The only special characters the page allows, when it lists them: "
            "exactly those characters, such as '!@#$'.",
        ),
    ] = None
    forbidden_characters: Annotated[
        str,
        Field(max_length=64, description="Single characters the page says not to use."),
    ] = ""

    @model_validator(mode="after")
    def _possible(self) -> Self:
        if self.min_length and self.max_length and self.min_length > self.max_length:
            raise PasswordRulesBroken("min_length is longer than max_length.")
        if self.max_length and self.max_length < SHORTEST:
            raise PasswordRulesBroken(
                f"The page takes at most {self.max_length} characters, and the Vault never makes "
                f"a password shorter than {SHORTEST} characters: ask the user for their own with "
                "RequestUserForm."
            )
        if both := sorted(set(self.required) & set(self.forbidden)):
            raise PasswordRulesBroken(f"{', '.join(both)} can't be both required and forbidden.")
        alphabets = self.alphabets()
        if missing := [kind for kind in self.required if not alphabets.get(kind)]:
            raise PasswordRulesBroken(f"No character the page allows is {', '.join(missing)}.")
        if not alphabets:
            raise PasswordRulesBroken("The rules leave no character to use.")
        if self.max_length and self.max_length < len(set(self.required)):
            raise PasswordRulesBroken("max_length is shorter than the kinds of character required.")
        return self

    def alphabets(self) -> dict[CharacterClass, str]:
        """Each kind of character the page allows, with the characters of it allowed."""
        symbols = self.symbols if self.symbols is not None else _CLASSES["symbols"]
        offered: dict[CharacterClass, str] = {
            **_CLASSES,
            # Only punctuation counts: a space or a letter given as a "symbol" is ignored.
            "symbols": "".join(dict.fromkeys(c for c in symbols if c in string.punctuation)),
        }
        allowed: dict[CharacterClass, str] = {}
        for kind, characters in offered.items():
            kept = "".join(c for c in characters if c not in self.forbidden_characters)
            if kind not in self.forbidden and kept:
                allowed[kind] = kept
        return allowed

    def length(self) -> int:
        """How long the password is: strong, inside the page's bounds."""
        longest = self.max_length or _LONGEST
        return min(max(_STRONG, self.min_length or 0), longest)


def generated_password(rules: PasswordRules) -> SecretStr:
    """A new random password that follows `rules`: one of every kind of character allowed (every
    required kind at least, when it is too short to hold them all), the rest from them all."""
    alphabets = rules.alphabets()
    length = rules.length()
    random = secrets.SystemRandom()
    required = list(dict.fromkeys(rules.required))
    kinds: list[CharacterClass] = [*required, *(each for each in alphabets if each not in required)]
    every = "".join(alphabets.values())
    characters = [secrets.choice(alphabets[each]) for each in kinds[:length]]
    characters += [secrets.choice(every) for _ in range(length - len(characters))]
    random.shuffle(characters)
    return SecretStr("".join(characters))
