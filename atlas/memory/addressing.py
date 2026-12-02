"""Who a line speaks to: memory is stored about "the user", as Grok Bot stores it and the model
reads it ("The user's name is Ian"), and shown to the user as "you" ("Your name is Ian")
(docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md).

`as_you` turns a stored line into the words a page shows: "the user" becomes "you" (its verb put
to agree: "The user prefers" is "You prefer"), "the user's" "your" (or "yours" with no word after
it), and, in a line naming the user, a "you" that meant Atlas becomes "Atlas" so the two never
read alike. `in_its_voice` turns the user's new words for a line back: a line the page showed in
the second person is stored with "you" read as the user again; any other line keeps the user's
words as typed, since there "you" is Atlas and "I" is the user, as in anything they tell Atlas.

A Rolodex page, a source note and a page's overview are about someone else, so there
(`as_you(text, on_a_page=True)`) only "the user" is the user: a "you" is the user's own mark
(**You said**) or someone's words in a note, and "they" is who the page is about, so both stay
as written (seen 2026-11-16: a page showed "**Atlas said**" and a source an email's "Could Atlas
send the pricing").

Either way the verb right after its subject agrees with it, adverbs aside and wherever in the
sentence the subject stands ("Emails the user sends are short" is "Emails you send are short"),
and so do verbs joined to it; a word later in the line, or a thing that only looks like a verb,
is left alone ("surveys and focus groups"). Read back, a "you" later in a sentence already about
the user is "they" again, as `as_you` reads "they".

Words in quotes, code, links and HTML comments are never changed: they are someone's own words
or a name; nor is the "you" of "thank you", a phrase said of nobody. A line that doesn't name
the user is left as it is. "They" and "their" become "you"
and "your" only later in a sentence whose subject is the user, with nobody else named before
them (a name, a word for a person, a plural): "The user keeps a work address beside their
Gmail" is "You keep a work address beside your Gmail", but in "The user met Dana and liked their
pitch" whom "their" means can't be told from the words, so it stays. "Them" stays too when the
sentence named someone or some things before the user, as a lesson names its kind of card first:
"Podcast invitations: bring them quietly; the user never answers them" is "...; you never answer
them".
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

# Spans whose words stay as written: code (fenced, indented under a blank line, or inline), a
# wiki link, a link's target, an HTML comment, and quoted words (straight or curly quotes; an
# apostrophe inside a word doesn't end a quote).
_KEPT = (
    r"```.*?```"
    r"|~~~.*?~~~"
    r"|\n[ \t]*\n(?: {4}|\t)[^\n]*(?:\n(?: {4}|\t)[^\n]*)*"
    r"|``[^\n]*?``"
    r"|`[^`\n]*`"
    r"|\[\[[^\]\n]*\]\]"
    r"|\]\([^)\n]*\)"
    r"|<!--.*?-->"
    r'|"[^"\n]*"'
    r"|“[^”\n]*”"
    r"|‘(?:[^’\n]|’(?=\w))*’"
    r"|(?<![\w'’])'(?:[^'\n]|'(?=\w))*'(?!\w)"
)
_WORD = r"[^\W\d_]+(?:['’][^\W\d_]+)*"
_TOKEN = re.compile(rf"(?P<kept>{_KEPT})|(?P<word>{_WORD})|(?P<gap>\s+)|(?P<mark>.)", re.DOTALL)

# Words after which a clause begins, so a name after them is its subject.
_CLAUSE_WORDS = frozenset(
    {
        *("and", "but", "or", "so", "because", "when", "whenever", "while", "if", "unless"),
        *("that", "since", "although", "though", "until", "once", "where", "whether", "as"),
        *("after", "before", "then", "who", "how", "why", "what", "which"),
    }
)
# Marks after which a clause begins.
_CLAUSE_MARKS = frozenset(".;:!?(—–-*#>[,")
# Words that join a second verb to a subject's first.
_JOINING = frozenset({"and", "but", "or"})
# Words after "user" that make it part of a name for something else ("the user experience").
_COMPOUNDS = frozenset(
    {
        *("interface", "experience", "onboarding", "research", "base", "account", "accounts"),
        *("journey", "persona", "personas", "story", "stories", "flow", "feedback", "adoption"),
        *("testing", "guide", "manual", "id", "data", "count", "growth", "retention", "group"),
        *("engagement", "acquisition", "agent", "role", "roles", "permissions", "license"),
    }
)
# Words that may stand between a subject and its verb.
_ADVERBS = frozenset(
    {
        *("also", "always", "often", "usually", "never", "sometimes", "rarely", "still"),
        *("only", "just", "already", "generally", "typically", "mostly", "really", "now"),
        *("normally", "currently", "mainly", "seldom", "ever", "even", "much", "strongly"),
        *("personally", "actually", "certainly", "definitely", "probably", "no", "longer"),
    }
)
# Words ending in -ly that are verbs, never adverbs.
_LY_VERBS = frozenset({"apply", "reply", "supply", "rely", "comply", "multiply", "imply", "fly"})
# Words ending in -s that are never a verb's -s form.
_NOT_VERBS = frozenset(
    {
        *("always", "sometimes", "perhaps", "thus", "less", "unless", "as", "plus", "its"),
        *("his", "hers", "this", "us", "yes", "across", "towards", "besides", "afterwards"),
        *("nowadays", "regardless", "nevertheless", "news", "series", "whereas", "was", "is"),
    }
)
# The third person's forms whose plain form isn't the word less its -s, and back.
_IRREGULAR = {
    "is": "are",
    "was": "were",
    "has": "have",
    "does": "do",
    "isn't": "aren't",
    "wasn't": "weren't",
    "hasn't": "haven't",
    "doesn't": "don't",
}
_IRREGULAR_BACK = {plain: third for third, plain in _IRREGULAR.items()}
# Verbs whose plain form ends in one "s". They are read only right after their subject: joined
# later in a line, the plain form is as likely a thing ("surveys and focus groups").
_ENDS_IN_S = {
    "focuses": "focus",
    "refocuses": "refocus",
    "biases": "bias",
    "buses": "bus",
    "gases": "gas",
}
_ENDS_IN_S_BACK = {plain: third for third, plain in _ENDS_IN_S.items()}
# The forms of "be" after "you", which never follow it when it is what a verb acts on.
_BE_AFTER_YOU = frozenset({"are", "were", "aren't", "weren't"})
# Words that liken, after which the user is who something is likened to ("people like you are").
_LIKENING = frozenset({"like", "unlike", "except"})
# Words that show a clause has a verb of its own.
_FINITE = (
    frozenset(_IRREGULAR)
    | frozenset(_IRREGULAR_BACK)
    | frozenset({"will", "would", "can", "could", "should", "shall", "may", "might", "must", "did"})
)
# Verbs of saying and thinking, after which "you" begins what was said ("says you own it").
_SAYING = frozenset(
    {
        *("say", "says", "said", "think", "thinks", "thought", "believe", "believes", "believed"),
        *("claim", "claims", "claimed", "mean", "means", "meant", "hope", "hopes", "hoped"),
        *("assume", "assumes", "assumed", "suggest", "suggests", "suggested", "confirm"),
        *("confirms", "confirmed", "mention", "mentions", "mentioned", "note", "notes", "noted"),
    }
)
# Words that lead in a thing, so "you" right after the thing begins a clause hung on it ("the
# company you work at").
_DETERMINERS = frozenset(
    {
        *("the", "a", "an", "this", "that", "these", "those", "every", "each", "any", "all"),
        *("some", "no", "my", "our", "his", "her", "their", "your", "its", "which", "what"),
    }
)
# Words after "you" that take no -s: helpers, past forms and words that aren't verbs.
_NO_S = frozenset(
    {
        *("will", "would", "can", "could", "should", "shall", "may", "might", "must", "did"),
        *("won't", "wouldn't", "can't", "cannot", "couldn't", "shouldn't", "mustn't", "didn't"),
        *("had", "hadn't", "went", "met", "said", "told", "made", "sent", "got", "took", "gave"),
        *("wrote", "spoke", "ran", "came", "saw", "knew", "thought", "bought", "sold", "left"),
        *("kept", "found", "felt", "built", "lost", "paid", "brought", "began", "chose", "drove"),
        *("flew", "forgot", "grew", "heard", "held", "led", "meant", "sat", "slept", "spent"),
        *("stood", "taught", "threw", "understood", "won", "wore", "woke", "became", "caught"),
        *("and", "or", "but", "too", "both", "all", "alone", "yourself", "two", "each"),
        *("you", "they", "we", "he", "she", "it", "i"),
    }
)
# What follows "the user's" when it is "the user is" or "has", not whose.
_SHORT_FOR_IS = frozenset(
    {"not", "based", "located", "going", "currently", "still", "also", "always", "never"}
)
# Words after which a word joined by "and" reads as one more thing in a list ("emails and calls
# before noon"), not a second verb ("and hates cold calls").
_AFTER_A_LIST = frozenset(
    {
        *("to", "on", "in", "with", "for", "at", "about", "from", "by", "before", "after"),
        *("during", "over", "under", "of", "than"),
    }
)
# "They" and its forms, as said of the user to them.
_THEY = {
    "they": "you",
    "them": "you",
    "their": "your",
    "theirs": "yours",
    "themselves": "yourself",
    "themself": "yourself",
    "they're": "you're",
    "they've": "you've",
    "they'll": "you'll",
    "they'd": "you'd",
}
# Words for a person "they" or "their" may mean instead of the user.
_SOMEONE = frozenset(
    {
        *("colleague", "manager", "boss", "client", "customer", "buyer", "champion", "prospect"),
        *("contact", "friend", "partner", "founder", "team", "rep", "lead", "someone", "somebody"),
        *("everyone", "everybody", "anyone", "anybody", "person", "people", "who", "whom"),
        *("wife", "husband", "son", "daughter", "kid", "child", "mother", "father", "peer"),
        *("cofounder", "investor", "assistant", "recruiter", "candidate", "vendor", "user"),
    }
)
# Verbs that give someone something, so "the user" after one is who gets it, not a subject: in
# "emails the user updates" the -s word after it is a thing, not their verb.
_GIVING = frozenset(
    {
        *("give", "gives", "gave", "given", "send", "sends", "sent", "show", "shows", "showed"),
        *("tell", "tells", "told", "offer", "offers", "offered", "email", "emails", "emailed"),
        *("owe", "owes", "owed", "bring", "brings", "brought", "hand", "hands", "handed"),
        *("ask", "asks", "asked", "pay", "pays", "paid", "teach", "teaches", "taught"),
        *("buy", "buys", "bought", "get", "gets", "got", "lend", "lends", "lent", "promise"),
        *("promises", "promised", "forward", "forwards", "forwarded", "text", "texts", "texted"),
        *("message", "messages", "messaged", "write", "writes", "wrote", "leave", "leaves"),
        *("left", "find", "finds", "found", "cost", "costs", "save", "saves", "saved", "earn"),
        *("earns", "earned", "win", "wins", "won", "wish", "wishes", "wished", "grant", "grants"),
        *("granted", "make", "makes", "made", "sell", "sells", "sold", "pass", "passes"),
        *("passed", "charge", "charges", "charged", "call", "calls", "called"),
    }
)
# Marks that end a sentence.
_SENTENCE_ENDS = frozenset(".!?")
# Words that lead in a thing a verb acts beside, not on.
_PREPOSITIONS = _AFTER_A_LIST | frozenset(
    {"beside", "besides", "near", "across", "through", "into", "onto", "within", "without"}
)
# Contractions of "you": what each says spelled out, after the subject.
_YOU_CONTRACTED = {"you're": "is", "you've": "has", "you'll": "will", "you'd": "would"}
# The user's own reflexive and possessive forms.
_YOURS = {"your": "the user's", "yours": "the user's", "yourself": "themselves"}
# The user's forms later in a sentence that is already about them: "they", as `_THEY` shows it.
_THEIR_OWN = {
    "your": "their",
    "yours": "theirs",
    "yourself": "themselves",
    "you're": "they're",
    "you've": "they've",
    "you'll": "they'll",
    "you'd": "they'd",
}
_ATLAS_YOURS = {"your": "Atlas's", "yours": "Atlas's", "yourself": "itself"}


@dataclass
class _Token:
    kind: str
    text: str

    @property
    def folded(self) -> str:
        return self.text.casefold().replace("’", "'")


def as_you(text: str, *, on_a_page: bool = False) -> str:
    """A stored line as the user reads it, said to them; a line that doesn't name the user as it
    is. `on_a_page`: the text is a Rolodex page's, a source note's or an overview's, where "you"
    and "they" are never Atlas or the user and stay as written."""
    tokens = _tokens(text)
    # A page writes "the user"; there a sentence's bare "User" is about users ("User churn").
    bare = not on_a_page
    if not any(_user_at(tokens, i, bare=bare) for i in range(len(tokens))):
        return text
    out: list[str] = []
    # Whether "they" here would mean the user: in a sentence whose subject is the user, with
    # nobody else named since.
    theirs = False
    # Whether the sentence named someone or some things before the user, whom a later "them"
    # means instead ("Podcast invitations: bring them quietly; the user never answers them").
    named_before = False
    i = 0
    while i < len(tokens):
        if (found := _user_at(tokens, i, bare=bare)) is not None:
            end, possessive = found
            capital = tokens[i].text[:1].isupper()
            if possessive:
                after = _next_word(tokens, end)
                if after is not None and tokens[after].folded == "been":
                    out.append(_cased("you've", capital))
                elif after is not None and tokens[after].folded in _SHORT_FOR_IS:
                    out.append(_cased("you're", capital))
                else:
                    whose = after is None or tokens[after].folded == "to"
                    out.append(_cased("yours" if whose else "your", capital))
            else:
                out.append(_cased("you", capital))
                if _starts_clause(tokens, i):
                    _agree(tokens, end, _PLAIN)
                    theirs = True
                elif _is_subject_by_its_verb(tokens, i, end):
                    _agree(tokens, end, _PLAIN)
            i = end
            continue
        token = tokens[i]
        if on_a_page or _thanked(tokens, i):
            out.append(token.text)
        elif token.kind == "word" and token.folded in ("you", *_YOU_CONTRACTED, *_ATLAS_YOURS):
            out.append(_atlas(tokens, i))
        elif (
            token.kind == "word"
            and theirs
            and token.folded in _THEY
            and not (named_before and token.folded == "them")
        ):
            changed = _THEY[token.folded]
            changed = changed.replace("'", "’") if "’" in token.text else changed
            out.append(_cased(changed, token.text[:1].isupper()))
        else:
            out.append(token.text)
            ends = _ends_who_they_are(tokens, i)
            if token.kind != "word":
                named_before = named_before and not ends
            elif not theirs:
                named_before = named_before or ends
            theirs = theirs and not ends
        i += 1
    return "".join(out)


def _is_subject_by_its_verb(tokens: list[_Token], start: int, end: int) -> bool:
    """Whether "the user" from `start` to `end` is a subject, mid-clause, told by the verb right
    after it, adverbs aside ("says the user is busy", "the company the user works at"). After a
    preposition the user is what it leads in ("what matters to the user is speed"). "Is", "has"
    and their kind can't follow any other object; another -s word can, after a verb that gives
    the user something ("Priya emails the user updates"), so there it is a thing, not their verb,
    unless that word is a thing itself with the user's clause hung on it ("Emails the user sends
    are short", `_heads_a_clause`)."""
    at = _verb_after(tokens, end)
    if at is None:
        return False
    before = _previous(tokens, start)
    led_in = tokens[before].folded if before is not None and tokens[before].kind == "word" else ""
    if led_in in _PREPOSITIONS or led_in in _LIKENING:
        return False
    if tokens[at].folded in _IRREGULAR:
        return True
    if _PLAIN.after_subject(tokens[at].folded) is None:
        return False
    return before is None or led_in not in _GIVING or _heads_a_clause(tokens, before, at)


def _you_are_subject_by_your_verb(tokens: list[_Token], i: int) -> bool:
    """Whether the "you" at `i`, mid-clause in words said to the user, is a subject, as
    `_is_subject_by_its_verb` tells it of "the user". A plain verb says less than an -s form, so
    what stands before must show a clause begins: a verb of saying ("says you own it"), a thing
    the clause hangs on ("Emails you send are short", "the company you work at"); "are" and
    "were" alone are enough."""
    at = _verb_after(tokens, i + 1)
    before = _previous(tokens, i)
    if at is None or before is None or tokens[before].kind != "word":
        return False
    said = tokens[before].folded
    if said in _PREPOSITIONS or said in _LIKENING:
        return False
    if tokens[at].folded in _BE_AFTER_YOU:
        return True
    if _THIRD.after_subject(tokens[at].folded) is None:
        return False
    if said in _SAYING or _heads_a_clause(tokens, before, at):
        return True
    led_in = _previous(tokens, before)
    return (
        said not in _GIVING
        and led_in is not None
        and tokens[led_in].kind == "word"
        and (tokens[led_in].folded in _DETERMINERS or tokens[led_in].folded.endswith("'s"))
    )


def _heads_a_clause(tokens: list[_Token], thing: int, verb: int) -> bool:
    """Whether the word at `thing` is a plural opening its clause with a clause of the user's
    hung on it, whose verb is at `verb`: the clause it opens has a verb of its own after that
    ("Emails the user sends are short"). With none, it is a verb whose subject was left out
    ("Emails the user updates every Friday")."""
    if not _starts_clause(tokens, thing) or _plain(tokens[thing].folded) is None:
        return False
    for i in range(verb + 1, len(tokens)):
        token = tokens[i]
        if token.kind == "mark" and token.text in _SENTENCE_ENDS and not _inside_a_word(tokens, i):
            return False
        if token.kind == "word" and token.folded in _FINITE:
            return True
        if token.kind == "word" and token.folded in _CLAUSE_WORDS - _JOINING:
            return False
    return False


def _ends_who_they_are(tokens: list[_Token], i: int) -> bool:
    """Whether the token at `i` ends a sentence, or names someone "they" may mean instead of the
    user: a name, a word for a person, a plural."""
    token = tokens[i]
    if token.kind == "mark":
        return token.text in _SENTENCE_ENDS and not _inside_a_word(tokens, i)
    if token.kind == "gap":
        return "\n" in token.text
    if token.kind != "word":
        return False
    folded = token.folded
    named = token.text[:1].isupper() and not _starts_sentence(tokens, i)
    return named or folded in _SOMEONE or _plain(folded) is not None


def in_its_voice(stored: str, words: str) -> str:
    """The user's `words` for the line now reading `stored`, as the line is to be stored: read
    back from the second person when the page showed the line in it (`as_you`), else as typed."""
    return _as_the_user(words) if as_you(stored) != stored else words


def _as_the_user(words: str) -> str:
    """Words said to the user, about the user: "you" is "the user" again, and later in a sentence
    whose subject is the user, with nobody else named since, "they" (as `as_you` reads "they")."""
    tokens = _tokens(words)
    # As the page showed them: `tokens` change as their verbs are put to agree.
    shown = _tokens(words)
    out: list[str] = []
    theirs = False
    for i, token in enumerate(tokens):
        folded = token.folded
        capital = token.text[:1].isupper()
        if token.kind != "word" or _thanked(tokens, i):
            out.append(token.text)
            theirs = theirs and not _ends_who_they_are(shown, i)
        elif theirs and (they := _as_they(tokens, i)) is not None:
            out.append(_cased(they.replace("'", "’") if "’" in token.text else they, capital))
        elif folded == "you":
            out.append(_cased("the user", capital))
            if _starts_clause(tokens, i):
                _agree(tokens, i + 1, _THIRD)
                theirs = True
            elif _you_are_subject_by_your_verb(tokens, i):
                _agree(tokens, i + 1, _THIRD)
        elif folded in _YOU_CONTRACTED:
            out.append(_cased(f"the user {_YOU_CONTRACTED[folded]}", capital))
            if _starts_clause(tokens, i):
                _agree(tokens, i + 1, _THIRD, first_done=True)
                theirs = True
        elif folded in _YOURS:
            out.append(_cased(_YOURS[folded], capital))
        else:
            out.append(token.text)
            theirs = theirs and not _ends_who_they_are(shown, i)
    return "".join(out)


def _as_they(tokens: list[_Token], i: int) -> str | None:
    """The word at `i`, one for the user in a sentence already about them, as "they"; None when
    it isn't one, or is a "you" that neither begins a clause nor follows a preposition, which
    stays "the user"."""
    folded = tokens[i].folded
    if folded in _THEIR_OWN:
        return _THEIR_OWN[folded]
    if folded != "you":
        return None
    before = _previous(tokens, i)
    said = tokens[before].folded if before is not None and tokens[before].kind == "word" else ""
    if said in _PREPOSITIONS:
        return "them"
    return "they" if said in _SAYING or _starts_clause(tokens, i) else None


def _thanked(tokens: list[_Token], i: int) -> bool:
    """Whether the word at `i` is the "you" of "thank you": a phrase, said of nobody."""
    before = _previous(tokens, i)
    return tokens[i].folded == "you" and before is not None and tokens[before].folded == "thank"


def _atlas(tokens: list[_Token], i: int) -> str:
    """A "you" in a stored line naming the user, which meant Atlas, as Atlas."""
    folded = tokens[i].folded
    if folded in _ATLAS_YOURS:
        return _ATLAS_YOURS[folded]
    if folded in _YOU_CONTRACTED:
        if _starts_clause(tokens, i):
            _agree(tokens, i + 1, _THIRD, first_done=True)
        return f"Atlas {_YOU_CONTRACTED[folded]}"
    if _starts_clause(tokens, i):
        _agree(tokens, i + 1, _THIRD)
    return "Atlas"


def _tokens(text: str) -> list[_Token]:
    return [_Token(match.lastgroup or "mark", match.group()) for match in _TOKEN.finditer(text)]


def _user_at(tokens: list[_Token], i: int, *, bare: bool) -> tuple[int, bool] | None:
    """Where "the user" (or "the user's", or with `bare` a sentence's bare "User") at `i` ends,
    and whether it is possessive; None when the user isn't named there."""
    token = tokens[i]
    if token.kind != "word":
        return None
    if token.folded == "the" and i + 2 < len(tokens):
        gap, name = tokens[i + 1], tokens[i + 2]
        if gap.text != " " or name.kind != "word":
            return None
        named, end = name.folded, i + 3
    elif bare and token.text in ("User", "User's", "User’s") and _starts_sentence(tokens, i):
        named, end = token.folded, i + 1
    else:
        return None
    if named not in ("user", "user's"):
        return None
    if end < len(tokens) and tokens[end].text in ("-", "/"):
        return None
    after = _next_word(tokens, end)
    if (
        named == "user"
        and after is not None
        and after == end + 1
        and tokens[after].folded in _COMPOUNDS
    ):
        return None
    return end, named == "user's"


def _starts_sentence(tokens: list[_Token], i: int) -> bool:
    before = _previous(tokens, i)
    return before is None or tokens[before].text in (".", "!", "?", "-", "*", "#", ">")


def _starts_clause(tokens: list[_Token], i: int) -> bool:
    """Whether the word at `i` begins a clause, so it is its subject when a verb follows."""
    before = _previous(tokens, i)
    if before is None:
        return True
    token = tokens[before]
    if token.kind == "kept" or "\n" in "".join(t.text for t in tokens[before + 1 : i]):
        return True
    if token.kind == "mark":
        return token.text in _CLAUSE_MARKS
    return token.folded in _CLAUSE_WORDS


def _agree(tokens: list[_Token], start: int, form: "_Form", *, first_done: bool = False) -> None:
    """Put the verb after a subject ending at `start` (skipping an aside and adverbs) into `form`,
    and the verbs joined to it by "and", "but" or "or" in the same clause."""
    at = _verb_after(tokens, start)
    if at is None:
        return
    if not first_done:
        _put(tokens, at, form.after_subject)
    i = at + 1
    # Whether a preposition stood since the last verb: "beside their Gmail and works on" joins a
    # verb, where "sells software and services to banks" lists a thing.
    led_in = False
    while (joined := _next_word_past_asides(tokens, i)) is not None:
        if tokens[joined].folded in _CLAUSE_WORDS - _JOINING:
            return
        if tokens[joined].folded in _JOINING:
            verb = _next_word(tokens, joined + 1)
            if verb is None:
                return
            if tokens[verb].text[:1].isupper():
                # "EMEA and APAC", "Dana and Priya": a name or an acronym, never a verb.
                i = verb + 1
                continue
            after = _next_word(tokens, verb + 1)
            irregular = tokens[verb].folded in _IRREGULAR or tokens[verb].folded in _IRREGULAR_BACK
            # "buyers and sellers in Europe" is a list: the word before "and" is of its kind.
            before = _previous(tokens, joined)
            listed = before is not None and _plain(tokens[before].folded) is not None
            if (
                irregular
                or (after is not None and tokens[after].folded not in _AFTER_A_LIST)
                or (led_in and not listed)
            ):
                _put(tokens, verb, form.joined)
            led_in = False
            i = verb + 1
            continue
        led_in = led_in or tokens[joined].folded in _PREPOSITIONS
        i = joined + 1


def _next_word_past_asides(tokens: list[_Token], i: int) -> int | None:
    """The next word at or after `i`, past a bracketed aside and a link's target, before any
    other mark that ends what goes with it."""
    while i < len(tokens):
        found = _next_word(tokens, i)
        if found is not None:
            return found
        at = _next_significant(tokens, i)
        if at is None:
            return None
        closing = {"(": ")", "[": "]"}.get(tokens[at].text)
        if closing is not None:
            ends = next((j for j in range(at + 1, len(tokens)) if tokens[j].text == closing), None)
            if ends is None:
                return None
            i = ends + 1
        elif (
            tokens[at].text.startswith("](")
            or tokens[at].text in (")", "]")
            or _inside_a_word(tokens, at)
        ):
            # A link's target, the end of an aside the walk is already in, or a mark inside a
            # word ("esoteria.ai").
            i = at + 1
        else:
            return None
    return None


def _inside_a_word(tokens: list[_Token], at: int) -> bool:
    """Whether the mark at `at` stands between two words with no space ("esoteria.ai")."""
    return 0 < at < len(tokens) - 1 and tokens[at - 1].kind == tokens[at + 1].kind == "word"


def _verb_after(tokens: list[_Token], start: int) -> int | None:
    """The word a subject ending at `start` acts by: past an aside ("The user, Dana, works") and
    adverbs."""
    at = _next_significant(tokens, start)
    if at is None:
        return None
    closing = {",": ",", "(": ")"}.get(tokens[at].text)
    if closing is not None:
        ends = next(
            (j for j in range(at + 1, min(len(tokens), at + 24)) if tokens[j].text == closing),
            None,
        )
        if ends is None:
            return None
        at = _next_significant(tokens, ends + 1)
    while at is not None and tokens[at].kind == "word" and _is_adverb(tokens[at].folded):
        at = _next_significant(tokens, at + 1)
    return at if at is not None and tokens[at].kind == "word" else None


def _put(tokens: list[_Token], at: int, form: Callable[[str], str | None]) -> None:
    token = tokens[at]
    changed = form(token.folded)
    if changed is not None:
        if "’" in token.text:
            changed = changed.replace("'", "’")
        tokens[at] = _Token("word", _cased(changed, token.text[:1].isupper()))


def _plain(word: str) -> str | None:
    """The plain form of a verb's -s form ("prefers" is "prefer"), or None when `word` isn't
    one, or is one read only right after its subject (`_ENDS_IN_S`)."""
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if (
        len(word) < 3
        or not word.endswith("s")
        or word in _NOT_VERBS
        or word in _ENDS_IN_S
        or word.endswith(("ss", "us", "is", "ous", "'s"))
    ):
        return None
    if word.endswith("ies"):
        return word[:-3] + "y" if len(word) > 4 else word[:-1]
    if word.endswith(("sses", "shes", "ches", "xes", "zzes", "oes")):
        return word[:-2]
    return word[:-1]


def _third(word: str) -> str | None:
    """A verb's -s form ("prefer" is "prefers"), or None when `word` takes none."""
    if word in _IRREGULAR_BACK:
        return _IRREGULAR_BACK[word]
    if (
        word in _NO_S
        or word in _IRREGULAR
        or (word.endswith("ed") and not word.endswith("eed"))
        or (word.endswith("ing") and len(word) > 5)
        or (word.endswith("s") and not word.endswith("ss"))
        or word.endswith(("'d", "'ll"))
    ):
        return None
    if word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "sh", "ch", "x", "z", "o")):
        return word + "es"
    return word + "s"


@dataclass(frozen=True)
class _Form:
    """A form verbs are put into to agree with their subject: how the verb right after the
    subject is read, and how one joined to it later is, which never takes `_ENDS_IN_S`."""

    after_subject: Callable[[str], str | None]
    joined: Callable[[str], str | None]


_PLAIN = _Form(lambda word: _ENDS_IN_S.get(word) or _plain(word), _plain)
_THIRD = _Form(lambda word: _ENDS_IN_S_BACK.get(word) or _third(word), _third)


def _is_adverb(word: str) -> bool:
    return word in _ADVERBS or (word.endswith("ly") and len(word) > 4 and word not in _LY_VERBS)


def _previous(tokens: list[_Token], i: int) -> int | None:
    return next((j for j in range(i - 1, -1, -1) if tokens[j].kind != "gap"), None)


def _next_significant(tokens: list[_Token], i: int) -> int | None:
    return next((j for j in range(i, len(tokens)) if tokens[j].kind != "gap"), None)


def _next_word(tokens: list[_Token], i: int) -> int | None:
    """The next word at or after `i`, before any mark that ends what goes with it."""
    for j in range(i, len(tokens)):
        if tokens[j].kind == "word":
            return j
        if tokens[j].kind in ("mark", "kept") and tokens[j].text not in ("’", "'"):
            return None
    return None


def _cased(words: str, capital: bool) -> str:
    return words[:1].upper() + words[1:] if capital else words
