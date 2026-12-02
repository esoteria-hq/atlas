"""The user's saved secrets a Mac coding job's start or follow-up carries never show when the
request is printed or logged, as its relay token doesn't."""

from atlas.api.contracts.mac_coding_jobs import CodingRelay, CodingReplyParams, CodingStartParams

SECRETS = {"GH_TOKEN": "ghp_dana0123456789"}
RELAY = CodingRelay(base_url="https://atlas.example.com/model-relay/dana/v1", token="relay-dana-01")


def test_a_mac_jobs_secrets_never_show_in_its_requests_printed() -> None:
    start = CodingStartParams(
        job_id="job-0123abcd",
        agent="atlas",
        repo="acme/private",
        work_branch="atlas/job-0123abcd",
        title="Fix the login",
        prompt="Fix the login loop.",
        brief="",
        relay=RELAY,
        secrets=SECRETS,
    )
    reply = CodingReplyParams(job_id="job-0123abcd", prompt="Also the footer.", secrets=SECRETS)

    for request in (start, reply):
        assert request.secrets == SECRETS
        assert "ghp_dana" not in repr(request) and "ghp_dana" not in str(request)
    assert "relay-dana" not in repr(start)
