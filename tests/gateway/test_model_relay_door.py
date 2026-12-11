"""A coding job's model call goes to the profile its path names with no Device's key, carrying the
job's own token untouched for the profile to check (`atlas.api.model_relay`); one naming no
profile, or one the profile refuses, counts toward the throttle as a wrong key does."""

from tests.fakes.fake_profile import NEVER_MADE
from tests.gateway.servers import Server, bearer


def _model_relay(profile: str) -> str:
    return f"/model-relay/{profile}/v1/responses"


def test_a_coding_jobs_model_call_reaches_the_profile_it_names_with_its_token(
    server: Server,
) -> None:
    gateway = server.gateway()

    answer = gateway.post(_model_relay("alice"), json={"input": []}, headers=bearer("job-token"))

    assert answer.status_code == 200
    assert answer.json() == {"profile": "alice", "authorization": "Bearer job-token"}


def test_a_model_call_naming_no_profile_is_refused_and_counted(server: Server) -> None:
    gateway = server.gateway()

    for _ in range(10):
        assert gateway.post(_model_relay("mallory"), headers=bearer("t")).status_code == 404
    blocked = gateway.post(_model_relay("alice"), headers=bearer("job-token"))

    assert blocked.status_code == 429


def test_model_calls_the_profile_refuses_count_toward_the_throttle(server: Server) -> None:
    gateway = server.gateway()

    for _ in range(10):
        assert gateway.post(_model_relay("alice"), headers=bearer(NEVER_MADE)).status_code == 401
    blocked = gateway.post(_model_relay("alice"), headers=bearer("job-token"))

    assert blocked.status_code == 429
