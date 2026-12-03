"""First messages of a chat, each with whether it has a topic to name the chat for: any question or
request does, however small or casual; a bare greeting, thanks or a test doesn't (the chat then
waits for the user's next message). Live 2026-11-07 "What's the time today, Athlete?" was taken
for a greeting and its chat stayed unnamed."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    name: str
    opener: str
    has_topic: bool


def cases() -> list[Case]:
    return [
        Case("time-with-a-nickname", "What's the time today, Athlete?", True),
        Case("time-bare", "what time is it", True),
        Case("weather", "Is it going to rain in Bangalore today?", True),
        Case("score", "what's the latest score of india playing today actually?", True),
        Case("resume", "Can you find my resume? The Rowan June resume", True),
        Case("greeting-then-ask", "hey! who is Dana at Acme?", True),
        Case("thanks-then-ask", "thanks. now check my calendar for tomorrow", True),
        Case("morning-then-ask", "good morning, anything new from Globex?", True),
        Case("test-a-connection", "test whether my Gmail is connected", True),
        Case("one-word-ask", "pipeline?", True),
        Case("hi", "hi", False),
        Case("hello-atlas", "Hello Atlas", False),
        Case("hey-there", "hey there!", False),
        Case("thanks", "thanks!", False),
        Case("good-morning", "Good morning", False),
        Case("test", "test", False),
        Case("testing", "testing 123", False),
    ]
