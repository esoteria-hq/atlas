"""A tool's result as the model reads it: scrubbed of secrets and wrapped with where it came from.
Every request sends the whole history again, so a result unchanged since, with no secret learned
since, is scrubbed once."""

import pytest

from atlas import source_evidence
from atlas.credential_values import remember


def _scrubs(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    scrubbed: list[str] = []
    redact = source_evidence.redact

    def counted(text: str) -> str:
        scrubbed.append(text)
        return redact(text)

    monkeypatch.setattr(source_evidence, "redact", counted)
    return scrubbed


def test_the_same_result_sent_again_is_scrubbed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    first = source_evidence.tool_result(
        '{"rows": 3}', tool="crm_search", call_id="call-1", from_others=True
    )
    scrubs = _scrubs(monkeypatch)

    again = source_evidence.tool_result(
        '{"rows": 3}', tool="crm_search", call_id="call-1", from_others=True
    )

    assert (again, scrubs) == (first, [])


def test_a_secret_learned_since_is_scrubbed_from_a_result_sent_again() -> None:
    secret = "sk-learned-after-the-first-send"
    content = f"The key is {secret}."
    assert secret in source_evidence.tool_result(
        content, tool="notes", call_id="call-1", from_others=False
    )

    remember(secret)

    assert secret not in source_evidence.tool_result(
        content, tool="notes", call_id="call-1", from_others=False
    )
