"""Where a Mac coding job's start may name the ref it starts from: a Repository's clone and a
Project folder's side copy start from it, and a new project has nothing to start it from."""

from typing import Any

import pytest
from pydantic import ValidationError

from atlas.api.contracts.mac_coding_jobs import CodingStartParams

START: dict[str, Any] = {
    "job_id": "job-0123abcd",
    "agent": "claude_code",
    "work_branch": "atlas/job-0123abcd",
    "title": "Fix the login",
    "prompt": "Fix the login loop.",
    "brief": "",
}


@pytest.mark.parametrize(
    "place", [{"repo": "acme/site"}, {"repo": None, "folder": "~/code/billing"}]
)
def test_a_repository_or_a_project_folder_starts_from_the_ref_named(place: dict[str, Any]) -> None:
    start = CodingStartParams.model_validate({**START, **place, "starting_ref": "release"})

    assert start.starting_ref == "release"


def test_a_new_project_takes_no_starting_ref() -> None:
    with pytest.raises(ValidationError, match="starting_ref"):
        CodingStartParams.model_validate({**START, "repo": None, "starting_ref": "release"})
