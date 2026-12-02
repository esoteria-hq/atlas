"""What a scripted chat run a helper's report woke answers with: a SendToUser that ends the turn,
since its plain words reach the user only by a send
(docs/adr/2026-11-16-a-woken-runs-words-reach-the-user-only-through-send-to-user.md)."""

from tests.fakes.fake_openai import ToolCall


def tell(words: str) -> ToolCall:
    """The woken run's message `words`, which ends its turn."""
    return ToolCall("SendToUser", {"content": words, "end_turn": True})
