"""Property-based security invariants across text redaction, off-limits file boundaries,
and forgotten-memory filtering."""

import base64
import json
import os
import urllib.parse
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from atlas import credential_values, text_security
from atlas.devices.local_folders import OffLimits
from atlas.memory.context import without_forgotten
from atlas.memory.forget import Forgetting
from atlas.memory.store import BLOCK_HEADERS
from tests import seeded_cases

assert seeded_cases is not None

SAFE_TEXT = st.text(
    alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters=("\x00",)),
    max_size=120,
)
SECRET_TOKENS = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    min_size=16,
    max_size=32,
).map(lambda body: f"secret_{body}")
SEGMENT = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-",
    min_size=1,
    max_size=16,
)
SECRET_FILENAMES = st.sampled_from(
    (".env", ".env.local", ".env.production", "id_rsa", "id_ed25519", "cert.pem", "store.p12")
)
SECRET_SUBPATHS = st.sampled_from((".ssh", ".aws", ".gnupg", ".config/gcloud", ".kube"))


@given(text=SAFE_TEXT)
def test_redact_variants_are_idempotent(text: str) -> None:
    once = text_security.redact(text)
    assert text_security.redact(once) == once
    log_once = text_security.redact_log(text)
    assert text_security.redact_log(log_once) == log_once
    screen_once = text_security.redact_screen(text)
    assert text_security.redact_screen(screen_once) == screen_once


@given(secret=SECRET_TOKENS, prefix=SAFE_TEXT, suffix=SAFE_TEXT)
def test_remembered_secret_never_leaks_across_plain_url_hex_base64_and_json(
    secret: str, prefix: str, suffix: str
) -> None:
    plain = f"{prefix} {secret} {suffix}"
    _ = text_security.redact(plain)
    credential_values.remember(secret)

    encoded_forms = (
        plain,
        f"url={urllib.parse.quote(secret)}",
        f"hex={secret.encode().hex()}",
        f"b64={base64.b64encode(secret.encode()).decode()}",
        json.dumps({"note": plain, "nested": json.dumps({"token": secret})}),
    )
    for sample in encoded_forms:
        cleaned = text_security.redact(sample)
        assert secret not in cleaned
        assert text_security.redact(cleaned) == cleaned


@given(
    kind=st.sampled_from(("openai", "github", "aws", "slack")),
    body=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
        min_size=24,
        max_size=40,
    ),
    wrapper=SAFE_TEXT,
)
def test_known_credential_shapes_never_survive_redact(kind: str, body: str, wrapper: str) -> None:
    if kind == "openai":
        token = f"sk-A1{body}"
    elif kind == "github":
        token = f"ghp_{body[:36].ljust(36, 'a')}"
    elif kind == "aws":
        token = f"AKIA{body.upper()[:16].ljust(16, 'A')}"
    else:
        token = f"xoxb-123456-{body[:12]}"
    cleaned = text_security.redact(f"{wrapper} {token} {wrapper}")
    assert token not in cleaned


@given(
    key=st.sampled_from(("api_key", "password", "secret", "authorization")),
    value=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789",
        min_size=4,
        max_size=24,
    ),
    var_name=st.sampled_from(("$API_KEY", "${SECRET_VAL}", "MY_ENV_VAR")),
    keep_value=st.text(alphabet="abcdefghijklm ", min_size=1, max_size=20),
)
def test_json_redaction_preserves_valid_json_masks_secrets_and_keeps_placeholders(
    key: str, value: str, var_name: str, keep_value: str
) -> None:
    payload = json.dumps({key: value, "safe_label": keep_value, "placeholder": {key: var_name}})
    cleaned = text_security.redact(payload)
    parsed = json.loads(cleaned)
    assert parsed[key] == "[REDACTED]"
    assert parsed["safe_label"] == keep_value
    assert parsed["placeholder"][key] == var_name


@given(
    secret_sub=SECRET_SUBPATHS,
    secret_file=SECRET_FILENAMES,
    tail=st.lists(SEGMENT, min_size=0, max_size=3),
)
def test_secret_names_and_secret_paths_always_override_mounted_carve_out(
    secret_sub: str, secret_file: str, tail: list[str]
) -> None:
    root = Path("/tmp/atlas-prop-home")
    atlas_home = root / ".atlas"
    mounted = atlas_home / "documents"
    policy = OffLimits(
        roots=(str(root / ".ssh"), str(root / ".aws")),
        secrets={
            ".ssh": ((),),
            ".aws": ((),),
            ".gnupg": ((),),
            ".config": (("gcloud",),),
            ".kube": ((),),
        },
        atlas_home=str(atlas_home),
        mounted=str(mounted),
        fold=str,
    )
    assert not policy(str(mounted / "notes" / "plan.md"))
    assert policy(str(mounted.joinpath(*tail, secret_file)))
    assert policy(str(mounted.joinpath(*tail, secret_sub, "item.txt")))
    assert policy(str(atlas_home / "vault.db"))


@given(
    base=st.sampled_from(("/home/u/.ssh", "/home/u/.aws", "/home/u/.atlas")),
    children=st.lists(SEGMENT, min_size=1, max_size=4),
)
def test_off_limits_is_closed_under_descendants_and_rejects_sibling_prefixes(
    base: str, children: list[str]
) -> None:
    policy = OffLimits(
        roots=("/home/u/.ssh", "/home/u/.aws"),
        secrets={".ssh": ((),), ".aws": ((),)},
        atlas_home="/home/u/.atlas",
        mounted=None,
        fold=str,
    )
    assert policy(base)
    descendant = os.path.join(base, *children)
    assert policy(descendant)
    sibling = f"{base}2"
    assert not policy(sibling)


@given(
    sub=st.sampled_from(("AppData", ".ssh", ".aws")),
    tail=st.lists(SEGMENT, min_size=1, max_size=3),
    flip_mask=st.integers(min_value=0, max_value=255),
)
def test_windows_off_limits_is_case_insensitive(sub: str, tail: list[str], flip_mask: int) -> None:
    policy = OffLimits(
        roots=("c:/users/u/.ssh", "c:/users/u/appdata"),
        secrets={".ssh": ((),), ".aws": ((),), "appdata": ((),)},
        atlas_home="c:/users/u/.atlas",
        mounted=None,
        fold=str.lower,
    )
    raw = os.path.join("C:/Users/u", sub, *tail)
    mixed = "".join(
        ch.upper() if (flip_mask >> (i % 8)) & 1 else ch.lower() for i, ch in enumerate(raw)
    )
    assert policy(raw) is True
    assert policy(mixed) is True


@given(
    secret_line=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz ",
        min_size=8,
        max_size=40,
    ).filter(lambda s: s.strip() != ""),
    outside=st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=40),
)
def test_forgetting_holds_own_wording_and_without_forgotten_is_idempotent(
    secret_line: str, outside: str
) -> None:
    line = " ".join(secret_line.split())
    forgetting = Forgetting(wordings=(line,), kept=())
    assert forgetting.holds(line)

    header = next(iter(BLOCK_HEADERS.values()))
    prompt = (
        f"Intro: {outside}\n"
        "<memory_context>\n"
        f"{header} [10/100 chars]\n"
        f"- {line}\n"
        "- keep this fact\n"
        "</memory_context>\n"
        f"Footer: {outside}\n"
    )
    once = without_forgotten(prompt, forgetting.holds)
    assert f"- {line}" not in once
    assert f"Intro: {outside}" in once
    assert f"Footer: {outside}" in once
    assert without_forgotten(once, forgetting.holds) == once
