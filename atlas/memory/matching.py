"""How a memory call finds the line it names: its text as a substring of exactly one line,
typography a model retypes differently folded and the prompt's "(you said in chat, …)" after a
copied line dropped, and a miss answered with the closest lines.
Hermes's `tools/memory_tool_store.py` (commit 517b5e1, see THIRD_PARTY_NOTICES.md). Also the two
word matches memory's searches share: a keyword search's score (`keyword_score`) and the lines
sharing the most words with a text (`sharing_words`)."""

import re
from typing import Any

from atlas.forgotten_topics import EMPTY_WORDS, stem

# Typography a model retypes differently from the stored entry: every quote and backtick becomes
# "'", every dash and minus "-"; whitespace runs become one space.
_MATCH_FOLD = str.maketrans(
    {
        **dict.fromkeys('"`‘’‚‛“”„‟', "'"),
        **dict.fromkeys("‐‑‒–—―−", "-"),
    }
)
# What a model copies from the prompt's bullets that the line's words don't hold.
_BULLET_MARKUP = re.compile(r"^\s*-\s+")
_WORD = re.compile(r"\w+")
# The longest word too short to tell what a text is about (`_telling`): alone, a short identifier.
_SHORT_ID = 2
# What a question is asked in, never what it is about.
_ASKED_IN = frozenset({"where", "which", "why", "whom", "whose"})
# When and where a line was learned, as the prompt shows it after the line ("(you said in chat,
# Oct 30, 2026)", `evidence.Evidence.words`): a model copying the line brings it along.
_LEARNED_WORDS = re.compile(
    r"\s*\((?:you said|heard|inferred from what you said)\b[^()]*, [A-Z][a-z]{2} \d{1,2}, \d{4}\)$"
)


def _normalize_for_match(text: str) -> str:
    # A newline over-escaped to a literal backslash-n also counts as whitespace.
    plain = _BULLET_MARKUP.sub("", text.replace("**", ""))
    return " ".join(plain.replace("\\n", " ").translate(_MATCH_FOLD).split())


def substring_matches(entries: list[str], old_text: str) -> list[int]:
    """Entries containing `old_text`: byte-exact first, else typography-folded, else without the
    words the prompt shows after a line for when and where it was learned."""
    if exact := [i for i, entry in enumerate(entries) if old_text in entry]:
        return exact
    needle = _normalize_for_match(old_text)
    if not any(char.isalnum() for char in needle):  # punctuation alone would select a whole entry
        return []
    folded = [_normalize_for_match(entry) for entry in entries]
    if found := [i for i, entry in enumerate(folded) if needle in entry]:
        return found
    bare = _LEARNED_WORDS.sub("", needle)
    if bare == needle or not any(char.isalnum() for char in bare):
        return []
    # The whole line was copied, so the line that is those words is the one meant.
    return [i for i, entry in enumerate(folded) if entry == bare] or [
        i for i, entry in enumerate(folded) if bare in entry
    ]


def find_unique_match(entries: list[str], old_text: str) -> tuple[int | None, bool]:
    """`(index, ambiguous)`. An entry equal to `old_text` wins outright, so a short entry stays
    addressable when a longer one contains it; distinct substring matches are ambiguous."""
    matches = [i for i, entry in enumerate(entries) if entry == old_text]
    matches = matches or substring_matches(entries, old_text)
    if len({entries[i] for i in matches}) > 1:
        return None, True
    return (matches[0] if matches else None), False


def no_match_error(entries: list[str], old_text: str, verb: str, **extra: Any) -> dict[str, Any]:
    """Names the fix: the entries sharing the most words with `old_text`, and a pointer when
    `old_text` spans several lines."""

    def words(text: str) -> set[str]:
        return set(re.findall(r"\w+", text.lower()))

    wanted = words(old_text)
    scored = sorted(
        ((len(wanted & words(entry)) / len(wanted), i) for i, entry in enumerate(entries))
        if wanted
        else [],
        key=lambda pair: (-pair[0], pair[1]),
    )
    closest = [entries[i] for score, i in scored[:3] if score >= 0.3]
    hint = " Name ONE line (one fact per line) at a time." if "\n" in old_text.strip() else ""
    where = " (closest_entries below)." if closest else "."
    message = (
        f"No entry matched '{old_text}'.{hint} Retry the {verb} with the text copied verbatim "
        f"from the intended entry{where}"
    )
    return {
        "success": False,
        "error": message,
        **({"closest_entries": closest} if closest else {}),
        **extra,
    }


def keywords(query: str) -> set[str]:
    """A search's terms: the query's distinctive words (`_telling`), case aside; for a query of
    one short identifier ("US", "$40"), that word, which only a whole word says
    (`keyword_score`); none for any other, which a search matches as a substring instead, as it
    does a short identifier no text holds as a word."""
    words = _WORD.findall(query.casefold())
    short_id = {words[0]} if len(words) == 1 and len(words[0]) <= _SHORT_ID else set[str]()
    return _telling(query) or short_id


def keyword_score(terms: set[str], text: str) -> int:
    """How many of `terms` one of `text`'s words says: it starts with the term, or is another
    form of it ("pricing" for "prices"), case aside; a short identifier only as a whole word, so
    "US" is never the start of "user"."""
    held = _WORD.findall(text.casefold())
    # "users" is no form of "the user", whom every other line names.
    stems = {stem(word) for word in held} - EMPTY_WORDS
    return sum(
        term in held
        if len(term) <= _SHORT_ID
        else stem(term) in stems or any(word.startswith(term) for word in held)
        for term in terms
    )


def sharing_words(entries: list[str], text: str, limit: int) -> list[int]:
    """The entries sharing the most words with `text` (at least one, in any of its forms, words of
    three letters or more that tell what a text is about), best first, then in order; at most
    `limit`."""
    wanted = _stems(text)
    scored = [
        (-shared, i) for i, entry in enumerate(entries) if (shared := len(_stems(entry) & wanted))
    ]
    return [i for _, i in sorted(scored)[:limit]]


def _telling(text: str) -> set[str]:
    """The words that say what `text` is about: not the common ones, nor those a question is asked
    in ("where does the user …"), which every other line holds too."""
    found = {word for word in _WORD.findall(text.casefold()) if len(word) > _SHORT_ID}
    return found - EMPTY_WORDS - _ASKED_IN


def _stems(text: str) -> set[str]:
    return {stem(word) for word in _telling(text)} - EMPTY_WORDS
