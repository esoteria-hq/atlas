"""A brief's title: its kind, then the name of the meeting it is about ("Post-meeting brief:
Hiring"), which `briefs.meeting_title` keeps apart. A morning brief's is its headline once it has
one (`briefs.title_by_headline`)."""

TITLES = {"morning": "Morning brief", "pre": "Pre-meeting brief", "post": "Post-meeting brief"}


def title(kind: str, meeting_title: str | None) -> str:
    return TITLES[kind] + ("" if meeting_title is None else ": " + meeting_title)
