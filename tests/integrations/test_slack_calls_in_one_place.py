"""Every Slack Web API call goes through `atlas.integrations.slack.call`, whose `_PROBLEMS` turns
Slack's error codes into the kinds of problem a connection has, so Slack's API address appears in
no other engine file."""

from pathlib import Path

import atlas

ENGINE = Path(atlas.__file__).parent
SLACK_API = "slack.com/api"
THE_ONE_PLACE = ENGINE / "integrations" / "slack.py"


def test_only_the_slack_integration_names_slacks_api() -> None:
    elsewhere = sorted(
        str(path.relative_to(ENGINE.parent))
        for path in ENGINE.rglob("*.py")
        if path != THE_ONE_PLACE and SLACK_API in path.read_text()
    )
    assert elsewhere == [], (
        f"{elsewhere} call Slack's Web API directly: call `atlas.integrations.slack.call` (or a "
        "method of the Slack connection) instead, so Slack's errors become the connection's "
        "problems."
    )
