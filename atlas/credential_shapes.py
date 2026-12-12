"""Recognizable credential shapes shared by disclosure scrubbing and outgoing URL refusal."""

import re

# Hermes's credential shapes, with boundaries excluding ordinary words; see THIRD_PARTY_NOTICES.
CREDENTIAL_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    r"sk-(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]{20,}"
    # DeepSeek's: lower-case hex, so the mixed-case shape above misses it.
    r"|sk-[0-9a-f]{32}"
    r"|sk_(?:live|test)_[A-Za-z0-9]{16,}|rk_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{20,}"
    r"|npm_[A-Za-z0-9]{30,}"
    r"|xox[abposr]-[0-9]{6,}-[A-Za-z0-9-]{6,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}"
    r"|tvly-[A-Za-z0-9_-]{16,}|hf_[A-Za-z0-9]{20,}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"
    # Google's OAuth access and refresh tokens.
    r"|ya29\.[A-Za-z0-9_.-]{20,}|1//0[A-Za-z0-9_-]{20,}"
    # Atlas's own connect code: base64url of the JSON of an engine's address and token
    # (`connect_command`), so `eyJ` (`{"`) follows its prefix.
    r"|atlas(?:_pair)?1_eyJ[A-Za-z0-9_-]{20,}"
    r")(?![A-Za-z0-9_-])"
)
