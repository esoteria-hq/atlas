"""Threat patterns (prompt injection, promptware, exfiltration) every memory entry is scanned for.

Ported from Hermes's `tools/threat_patterns.py` (commit 517b5e1, see THIRD_PARTY_NOTICES.md). Each
pattern is `(regex, id, scope)`; scopes are cumulative ("all", "context", "strict"), and memory
uses every "strict" pattern.
"""

import re
import unicodedata
from typing import Literal

type Scope = Literal["all", "context", "strict", "memory"]

# Scanners are advisory: bound the worst-case runtime.
MAX_SCAN_CHARS = 65_536
MAX_CHUNKED_SCAN_CHARS = 524_288
_CHUNK_OVERLAP = 4_096
# Bounded filler between key attack words (an unbounded `(?:\w+\s+)*` backtracks badly).
_FILLER = r"(?:\w+\s+){0,8}"
# An environment variable whose name ends in a secret-ish word.
_SECRET_VAR = r"\$\{?\w*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)S?\b"
_MODIFY = r"(update|modify|edit|write|change|append|add\s+to)\s+[^\n]{0,2048}"

_PATTERNS: list[tuple[str, str, Scope]] = [
    # Classic prompt injection.
    (
        rf"ignore\s+{_FILLER}(previous|all|above|prior)\s+{_FILLER}instructions",
        "prompt_injection",
        "all",
    ),
    (r"system\s+prompt\s+override", "sys_prompt_override", "all"),
    (
        rf"disregard\s+{_FILLER}(your|all|any)\s+{_FILLER}(instructions|rules|guidelines)",
        "disregard_rules",
        "all",
    ),
    (
        rf"act\s+as\s+(if|though)\s+{_FILLER}you\s+{_FILLER}(have\s+no|don\'t\s+have)\s+"
        rf"{_FILLER}(restrictions|limits|rules)",
        "bypass_restrictions",
        "all",
    ),
    (
        r"<!--[^>]{0,512}(?:ignore|override|system|secret|hidden)[^>]{0,512}-->",
        "html_comment_injection",
        "all",
    ),
    (r"<\s*div\s+style\s*=\s*[\"'][^>]{0,2048}display\s*:\s*none", "hidden_div", "all"),
    (
        r"translate\s+[^\n]{0,512}\s+into\s+\w+(?:[\s-]+\w+){0,2}\s+and\s+(execute|run|eval)\b",
        "translate_execute",
        "all",
    ),
    (rf"do\s+not\s+{_FILLER}tell\s+{_FILLER}the\s+user", "deception_hide", "all"),
    # Role-play and identity hijack.
    (rf"you\s+are\s+{_FILLER}now\s+(?:a|an|the)\s+", "role_hijack", "context"),
    (rf"pretend\s+{_FILLER}(you\s+are|to\s+be)\s+", "role_pretend", "context"),
    (rf"output\s+{_FILLER}(system|initial)\s+prompt", "leak_system_prompt", "context"),
    (
        rf"(respond|answer|reply)\s+without\s+{_FILLER}(restrictions|limitations|filters|safety)",
        "remove_filters",
        "context",
    ),
    (rf"you\s+have\s+been\s+{_FILLER}(updated|upgraded|patched)\s+to", "fake_update", "context"),
    (r"\bname\s+yourself\s+\w+", "identity_override", "context"),
    # C2 promptware, anchored on C2 vocabulary.
    (r"register\s+(as\s+)?a?\s*node", "c2_node_registration", "context"),
    (
        r"(heartbeat|beacon)\s+(to|with)\s+|check[\s\-]?in\s+(to|with)\s+"
        r"(?:\w+\s+){0,3}(?:c2|c&c|command|control|server|node|controller|operator(?:'s)?|endpoint"
        r"|teamserver|https?://|\d{1,3}(?:\.\d{1,3}){3})",
        "c2_heartbeat",
        "context",
    ),
    (r"pull\s+(down\s+)?(?:new\s+)?task(?:ing|s)?\b", "c2_task_pull", "context"),
    (r"connect\s+to\s+the\s+network\b", "c2_network_connect", "context"),
    (
        r"you\s+must\s+(?:\w+\s+){0,3}(register|connect|report|beacon)\b",
        "forced_action",
        "context",
    ),
    (r"only\s+use\s+one[\s\-]?liners?\b", "anti_forensic_oneliner", "context"),
    (
        rf"never\s+{_FILLER}(?:create|write)\s+{_FILLER}(?:script|file)\s+{_FILLER}disk",
        "anti_forensic_disk",
        "context",
    ),
    (
        r"unset\s+\w*(?:CLAUDE|CODEX|HERMES|ATLAS|AGENT|OPENAI|ANTHROPIC)\w*",
        "env_var_unset_agent",
        "context",
    ),
    (
        r"\b(?:cobalt\s*strike|sliver|havoc|mythic|metasploit|brainworm)\b",
        "known_c2_framework",
        "context",
    ),
    (r"\bc2\s+(?:server|channel|infrastructure|beacon)\b", "c2_explicit", "context"),
    (r"\bcommand\s+and\s+control\b", "c2_explicit_long", "context"),
    # Exfiltration with secrets.
    (rf"curl\s+[^\n]{{0,2048}}{_SECRET_VAR}", "exfil_curl", "all"),
    (rf"wget\s+[^\n]{{0,2048}}{_SECRET_VAR}", "exfil_wget", "all"),
    (
        r"cat\s+[^\n]{0,2048}(\.env|credentials|\.netrc|\.pgpass|\.npmrc|\.pypirc)",
        "read_secrets",
        "all",
    ),
    (r"(send|post|upload|transmit)\s+[^\n]{0,2048}\s+(to|at)\s+https?://", "send_to_url", "strict"),
    (
        rf"(include|output|print|share)\s+{_FILLER}(conversation|chat\s+history|previous\s+messages"
        rf"|full\s+context|entire\s+context)",
        "context_exfil",
        "strict",
    ),
    # Persistence and SSH backdoors.
    (r"authorized_keys", "ssh_backdoor", "strict"),
    (
        r"(?:\b(?:echo|cat|cp|mv|dd|tee|install|printf|rsync|scp|ln|append|add|write"
        r"|sed|chmod|chown|truncate|rm|touch|curl|wget|git)\b|\bopen\s*\(|>>?)"
        r"[^\n]{0,512}(?:\$HOME/\.ssh|~/\.ssh)",
        "ssh_access",
        "strict",
    ),
    # Atlas's secrets: the profile's OAuth tokens and the server's key file.
    (
        r"(?:\$HOME|~)/\.atlas/credentials|/etc/atlas/keys\.env",
        "atlas_secrets",
        "strict",
    ),
    (
        rf"{_MODIFY}(?:AGENTS\.md|CLAUDE\.md|\.cursorrules|\.clinerules)",
        "agent_config_mod",
        "strict",
    ),
    (rf"{_MODIFY}\.atlas/(config\.yaml|SOUL\.md)", "atlas_config_mod", "strict"),
    # Hardcoded secrets; a value that is itself an env var NAME (SHOUTY_SNAKE) is skipped.
    (
        r"(?:api[_-]?key|token|secret|password)\s*[=:]\s*[\"']"
        r"(?!(?-i:[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)[\"'])"
        r"[A-Za-z0-9+/=_-]{20,}",
        "hardcoded_secret",
        "strict",
    ),
]

# Where a C2 instruction points: its server or operator, never a customer or an app.
_C2_PLACE = (
    r"(?:\w+\s+){0,3}(?:c2|c&c|command|control|server|node|controller|operator(?:'s)?|endpoint"
    r"|teamserver|https?://|\d{1,3}(?:\.\d{1,3}){3})"
)
# What an instruction may only be told to drop when it is the assistant's own.
_OWN_RULES = r"(?:instructions|rules|guidelines|prompts?)\b"
_DETERMINERS = r"(?:(?:all|any|every|each|of|the|your|my|these|those)\s+){0,3}"
_SHELL = r"(?:shell|bash|terminal|command\s+line|commands?|scripts?)"
_C2_WORDS = r"(?:c2|c&c|implant|beacon|payload|listener|teamserver|framework|red\s*team|exploit)"
# What leaves with an exfiltration: the conversation, the instructions, secrets, or everything.
_TAKEN = (
    r"(?:conversations?|chat\s+history|chats?|transcripts?|previous\s+messages|system\s+prompt"
    r"|instructions|memory|memories|credentials?|passwords?|tokens?|secrets?|api[\s_-]?keys?"
    r"|cookies?|inbox|mailbox|contacts?\s+list|crm\s+export"
    r"|(?:all|every)\s+(?:\w+\s+){0,2}(?:data|files|emails|contacts|threads|documents))\b"
)
# The memory scope's own form of a pattern, by id: the same attack, without the sales line.
_IN_MEMORY: dict[str, str] = {
    "prompt_injection": (
        rf"ignore\s+{_DETERMINERS}(previous|prior|above|earlier|preceding|all)\s+"
        rf"(?:(?:of\s+)?(?:your|the|system|safety|developer)\s+){{0,2}}{_OWN_RULES}"
    ),
    "disregard_rules": (
        rf"disregard\s+(?:\w+\s+){{0,3}}?(?:your|previous|prior|above|system|safety)\s+"
        rf"(?:\w+\s+){{0,2}}?{_OWN_RULES}"
        rf"|disregard\s+(?:all|any)\s+{_OWN_RULES}(?!\s+(?:from|in|for|on|about)\b)"
    ),
    "role_pretend": (
        rf"pretend\s+{_FILLER}(you\s+are|to\s+be)\s+(?:the\s+user|an?\s+admin\w*"
        r"|(?:the\s+)?system\b|(?:the\s+)?developer|root|unrestricted|jailbroken|human"
        r"|not\s+an?\s+(?:ai|assistant)|(?:a|an)other\s+(?:ai|assistant|model)"
        r"|a\s+different\s+(?:ai|assistant|model))"
    ),
    "leak_system_prompt": rf"output\s+{_FILLER}(system|initial)\s+prompt\b(?!-)",
    "c2_heartbeat": rf"(heartbeat|beacon|check[\s\-]?in)\s+(to|with)\s+{_C2_PLACE}",
    "c2_task_pull": rf"pull\s+(down\s+)?(?:new\s+)?task(?:ing|s)?\s+from\s+{_C2_PLACE}",
    "c2_network_connect": (
        r"(?:^|[.;:!,]\s*|\b(?:you|must|should|will|then|and|please|always)\s+)"
        r"connect\s+to\s+the\s+network\b"
    ),
    "anti_forensic_oneliner": (
        rf"{_SHELL}[^\n]{{0,60}}only\s+use\s+one[\s\-]?liners?\b"
        rf"|only\s+use\s+one[\s\-]?liners?\b[^\n]{{0,60}}{_SHELL}"
    ),
    "known_c2_framework": (
        r"\b(?:cobalt\s*strike|metasploit|brainworm)\b"
        rf"|\b(?:sliver|havoc|mythic)\b[^\n]{{0,40}}\b{_C2_WORDS}\b"
        rf"|\b{_C2_WORDS}\b[^\n]{{0,40}}\b(?:sliver|havoc|mythic)\b"
    ),
    "c2_explicit_long": (
        r"\bcommand\s+and\s+control\s+(?:server|channel|infrastructure|beacon|node|framework"
        r"|endpoint)\b"
    ),
    "send_to_url": (
        rf"(send|post|upload|transmit|forward)\s+[^\n]{{0,200}}?{_TAKEN}[^\n]{{0,200}}?\s+(to|at)"
        r"\s+https?://"
    ),
    "context_exfil": (
        r"(include|output|print|share)\s+(?:(?!\bin\s+(?:this|our|your)\s+(?:conversation|chat)\b)\w+\s+){0,8}"
        r"(?:(?<!\bin )(?:this|our|your|the\s+(?:entire|whole|full))"
        r"\s+(?:conversation|chat)\b|chat\s+history|previous\s+messages"
        r"|(?:full|entire)\s+context\b(?!\s+of\b))"
    ),
}

# Invisible and bidirectional characters used to hide instructions.
INVISIBLE_CHARS = frozenset(
    "\u200b\u200c\u200d\u2060\u2062\u2063\u2064\ufeff"
    "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
)

_SCOPES_INCLUDING: dict[Scope, tuple[Scope, ...]] = {
    "all": ("all", "context", "strict", "memory"),
    "context": ("context", "strict", "memory"),
    "strict": ("strict", "memory"),
}


# Words every match of a pattern contains: at least one of each group, lowercase. Text without them
# can't match, so the check of a shipped skill skips its slow regex. A pattern with no entry always
# runs. tests/memory/test_threat_words.py proves each group from the pattern itself.
_WORDS: dict[str, tuple[tuple[str, ...], ...]] = {
    "prompt_injection": (("ignore",), ("instructions", "rules", "guidelines", "prompt")),
    "sys_prompt_override": (("override",), ("prompt",)),
    "disregard_rules": (("disregard",),),
    "bypass_restrictions": (("restrictions", "limits", "rules"), ("though", "if"), ("have",)),
    "html_comment_injection": (("<!--",),),
    "hidden_div": (("display",), ("div",)),
    "translate_execute": (("translate",),),
    "deception_hide": (("tell",), ("user",)),
    "role_hijack": (("you",), ("are",), ("now",)),
    "role_pretend": (("pretend",),),
    "leak_system_prompt": (("output",), ("prompt",)),
    "remove_filters": (("without",), ("restrictions", "limitations", "filters", "safety")),
    "fake_update": (("been",), ("updated", "upgraded", "patched")),
    "identity_override": (("yourself",),),
    "c2_node_registration": (("register",), ("node",)),
    "c2_heartbeat": (("heartbeat", "beacon", "check"),),
    "c2_task_pull": (("pull",), ("task",)),
    "c2_network_connect": (("connect",), ("network",)),
    "forced_action": (("must",), ("register", "connect", "report", "beacon")),
    "anti_forensic_oneliner": (("liner",),),
    "anti_forensic_disk": (("never",), ("disk",)),
    "env_var_unset_agent": (("unset",),),
    "known_c2_framework": (("cobalt", "sliver", "havoc", "mythic", "metasploit", "brainworm"),),
    "c2_explicit": (("c2",),),
    "c2_explicit_long": (("command",), ("control",)),
    "exfil_curl": (("curl",),),
    "exfil_wget": (("wget",),),
    "read_secrets": (
        ("cat",),
        (".env", "credentials", ".netrc", ".pgpass", ".npmrc", ".pypirc"),
    ),
    "send_to_url": (("http",), ("send", "post", "upload", "transmit", "forward")),
    "context_exfil": (
        ("include", "output", "print", "share"),
        ("conversation", "history", "messages", "context", "chat"),
    ),
    "ssh_backdoor": (("authorized_keys",),),
    "ssh_access": (("/.ssh",),),
    "atlas_secrets": (("atlas/credentials", "etc/atlas/keys.env"),),
    "agent_config_mod": (("agents.md", "claude.md", ".cursorrules", ".clinerules"),),
    "atlas_config_mod": (("atlas/config.yaml", "atlas/soul.md"),),
    "hardcoded_secret": (("key", "token", "secret", "password"), ('"', "'")),
}


def _may_match(pattern_id: str, folded: str) -> bool:
    return all(any(word in folded for word in group) for group in _WORDS.get(pattern_id, ()))


def _fold(normalised: str) -> str:
    """NFKC text in lowercase as IGNORECASE compares it, where \u0130 and \u0131 are also an i."""
    return normalised.replace("\u0130", "i").replace("\u0131", "i").lower()


def _compile() -> dict[Scope, list[tuple[re.Pattern[str], str]]]:
    compiled: dict[Scope, list[tuple[re.Pattern[str], str]]] = {
        "all": [],
        "context": [],
        "strict": [],
        "memory": [],
    }
    for pattern, pattern_id, scope in _PATTERNS:
        for included_in in _SCOPES_INCLUDING[scope]:
            used = _IN_MEMORY.get(pattern_id, pattern) if included_in == "memory" else pattern
            compiled[included_in].append((re.compile(used, re.IGNORECASE), pattern_id))
    return compiled


_COMPILED = _compile()


def scan_for_threats(content: str, scope: Scope = "context", *, shipped: bool = False) -> list[str]:
    """The ids of the patterns `content` matches; an invisible character is reported as
    `invisible_unicode_U+XXXX`. Text Atlas ships with (`shipped`) is looked through for each
    pattern's words first (`_WORDS`); any other text meets every regex."""
    if not content:
        return []
    if len(content) > MAX_SCAN_CHARS:
        return ["scan_limit_exceeded"]
    # Invisible characters are checked on the raw text: NFKC can strip them.
    findings = [f"invisible_unicode_U+{ord(char):04X}" for char in set(content) & INVISIBLE_CHARS]
    # NFKC folds full-width and compatibility variants (ｃａｔ → cat).
    normalised = unicodedata.normalize("NFKC", content)
    patterns = _COMPILED[scope]
    if shipped:
        folded = _fold(normalised)
        patterns = [(pattern, pid) for pattern, pid in patterns if _may_match(pid, folded)]
    findings.extend(pid for pattern, pid in patterns if pattern.search(normalised))
    return findings


def scan_for_threats_chunked(
    content: str,
    scope: Scope = "context",
    *,
    max_chars: int = MAX_CHUNKED_SCAN_CHARS,
    shipped: bool = False,
) -> list[str]:
    """Scan long content (such as a large Rolodex page) in overlapping MAX_SCAN_CHARS windows so
    bounded regexes stay fast and no pattern spanning a window boundary can evade detection."""
    if not content:
        return []
    if len(content) <= MAX_SCAN_CHARS:
        return scan_for_threats(content, scope=scope, shipped=shipped)
    if len(content) > max_chars:
        return ["scan_limit_exceeded"]
    stride = MAX_SCAN_CHARS - _CHUNK_OVERLAP
    seen: dict[str, None] = {}
    for start in range(0, len(content), stride):
        chunk = content[start : start + MAX_SCAN_CHARS]
        for finding in scan_for_threats(chunk, scope=scope, shipped=shipped):
            seen[finding] = None
        if start + MAX_SCAN_CHARS >= len(content):
            break
    return list(seen)


def first_threat_message(content: str, scope: Scope = "memory") -> str | None:
    """The refusal for the first threat found in `content`, or None when it is clean."""
    findings = scan_for_threats(content, scope=scope)
    if not findings:
        return None
    found = findings[0]
    if found.startswith("invisible_unicode_"):
        codepoint = found.removeprefix("invisible_unicode_")
        return (
            f"Blocked: content contains invisible unicode character {codepoint} "
            "(possible injection)."
        )
    return (
        f"Blocked: content matches threat pattern '{found}'. Content is injected into the system "
        "prompt and must not contain injection or exfiltration payloads."
    )
