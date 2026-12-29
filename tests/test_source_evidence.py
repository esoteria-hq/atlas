"""A tool's result as the model reads it: scrubbed of secrets and wrapped with where it came
from."""

from atlas import source_evidence
from atlas.credential_values import remember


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
