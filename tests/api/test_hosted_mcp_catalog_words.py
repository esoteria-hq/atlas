"""Every app Connectors › Add an app offers reads as a plain name with one short line under it, and
its guide says the same (V38: `docs/handoff/fe-pass-2026-11/VIVEK-HANDOFF.md` on PR #304)."""

import re
from collections import Counter
from pathlib import Path

import pytest

from atlas.hosted_mcp_catalog import HostedPreset, presets

SKILLS = Path(__file__).resolve().parents[2] / "skills"
# A tile's line fits two lines at the card's size.
LINE_LIMIT = 90
# An id as a vendor's config names a server, such as `infobip-message` or `subtext-eu1`.
_SERVER_ID = re.compile(r"\b[a-z0-9]+(?:-[a-z0-9]+)+\b")
# A sentence's end inside the line, before its last word.
_INNER_STOP = re.compile(r"[.!?]\s+[A-Z]")


def _ids(found: list[HostedPreset]) -> list[str]:
    return [preset.id for preset in found]


def test_no_name_reads_like_a_config_id() -> None:
    assert _ids([p for p in presets() if "·" in p.name or _SERVER_ID.search(p.name)]) == []


def test_every_line_is_one_short_sentence_ending_in_a_full_stop() -> None:
    assert _ids([p for p in presets() if len(p.about) > LINE_LIMIT]) == []
    assert _ids([p for p in presets() if not p.about.endswith(".")]) == []
    assert _ids([p for p in presets() if _INNER_STOP.search(p.about)]) == []


def test_no_two_apps_share_a_line() -> None:
    shared = Counter(preset.about for preset in presets())
    assert _ids([p for p in presets() if shared[p.about] > 1]) == []


@pytest.mark.parametrize(
    ("app", "name", "about"),
    [
        (
            "infobip-mcp--infobip-message",
            "Infobip messaging",
            "Send messages through your Infobip account.",
        ),
        (
            "infobip-mcp--infobip-observe",
            "Infobip Observe",
            "Read traffic, cost and error-code metrics and message logs from your Infobip account.",
        ),
        (
            "beehiiv",
            "beehiiv",
            "Draft posts, organise subscribers and review how your beehiiv newsletter performs.",
        ),
        (
            "subtext--subtext-eu1",
            "Subtext (EU)",
            "Review Subtext session recordings and manage privacy rules, EU region.",
        ),
        ("harmonic", "Harmonic", "Discover, research, and enrich companies and people."),
    ],
)
def test_the_handoffs_words_and_the_guide_say_them(app: str, name: str, about: str) -> None:
    [preset] = [p for p in presets() if p.id == app]
    assert (preset.name, preset.about) == (name, about)
    guide = (SKILLS / preset.guide / preset.reference).read_text()
    assert guide.startswith(f"# {name} in Atlas\n")
    assert f"Capability context: {about}\n" in guide
