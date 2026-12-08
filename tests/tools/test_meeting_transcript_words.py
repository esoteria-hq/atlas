"""What ReadMeetingTranscript tells the model about transcripts it doesn't read."""

from atlas.tools.registry import definitions
from atlas.tools.toolsets import TOOLSETS


def test_it_doesnt_point_to_google_for_meet_transcripts_a_new_connection_cant_reach() -> None:
    descriptions = [
        str(tool["description"])
        for toolset in TOOLSETS
        for tool in definitions(toolset)
        if tool["name"] == "ReadMeetingTranscript"
    ]

    assert descriptions
    for description in descriptions:
        assert "Teams (SearchMicrosoftMethods)" in description
        assert "Meet" not in description
        assert "SearchGoogleMethods" not in description
