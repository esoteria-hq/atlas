"""Dictate: the take's transcript becomes the text to type, as said (no LLM pass).

docs/adr/2026-10-09-dictate-types-what-was-said.md
"""


def text_to_type(transcript: str) -> str:
    return transcript.strip()
