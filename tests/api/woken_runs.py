"""What a scripted chat run a helper's report woke answers with."""

from tests.fakes.fake_openai import ToolCall


def tell(words: str) -> ToolCall:
    """The woken run's message `words`, which ends its turn."""
    return ToolCall("SendToUser", {"content": words, "end_turn": True})
