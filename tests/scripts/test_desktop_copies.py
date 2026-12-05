"""The desktop's hand copies of engine values equal the engine's: each bound, word list and folder
the desktop spells out itself, read from its source."""

import re
from pathlib import Path
from typing import Any, TypeAliasType, get_args

import pytest
from pydantic import BaseModel

from atlas.api.contracts import coding_tool_setup, desktop_beats, desktop_glances, project_folders
from atlas.api.contracts import mac_commands as commands_contract
from atlas.api.contracts.compose import (
    ComposeAppActParams,
    OnScreen,
    OnScreenCard,
    SayPhraseShown,
)
from atlas.api.contracts.desktop_glances import Glance
from atlas.api.contracts.page_suggestions import (
    SuggestedPage,
    SuggestionLabel,
    SuggestionPickedParams,
)
from atlas.api.contracts.project_folders import GitHubOrigin
from atlas.harness import app_act_reading
from atlas.home_paths import OLD_TASK_FOLDER, OWN_FOLDERS
from atlas.integrations import openai_images
from atlas.store import message_files, published_files, rolodex_uploads
from atlas.store.published_files import CANVAS, DOC
from atlas.tools import imessage_files, mac_commands
from atlas.tools.action_decision.floor import MANY_PEOPLE

SRC = Path(__file__).resolve().parents[2] / "desktop" / "src"


def _source(path: str) -> str:
    return (SRC / path).read_text()


def _number(path: str, name: str) -> int:
    found = re.search(rf"\bconst {name} = ([\d_ *]+);", _source(path))
    assert found, f"{name} is not in {path}"
    value = 1
    for factor in found.group(1).replace("_", "").split("*"):
        value *= int(factor)
    return value


def _words(path: str, name: str) -> list[str]:
    found = re.search(rf"\bconst {name} = [^;]*?\[([^\]]*)\]", _source(path), re.S)
    assert found, f"{name} is not in {path}"
    return re.findall(r'"([^"]*)"', found.group(1))


def _most(model: type[BaseModel], field: str) -> int:
    return _longest(model.model_fields[field].metadata)


def _most_of(alias: TypeAliasType) -> int:
    return _longest(get_args(alias.__value__)[1].metadata)


def _longest(metadata: list[Any]) -> int:
    return next(m.max_length for m in metadata if getattr(m, "max_length", None) is not None)


@pytest.mark.parametrize(
    ("path", "name", "engine"),
    [
        ("renderer/app/shell/heard.ts", "READ_AT_MOST", _most(ComposeAppActParams, "phrases")),
        ("renderer/app/shell/heard.ts", "PHRASE_CHARS", _most(SayPhraseShown, "words")),
        ("renderer/app/shell/heard.ts", "PAGE_CHARS", _most(OnScreen, "page")),
        ("renderer/app/shell/heard.ts", "KIND_CHARS", _most(OnScreenCard, "kind")),
        ("renderer/app/shell/heard.ts", "SUMMARY_CHARS", _most(OnScreenCard, "summary")),
        ("renderer/api/live-page-asks.ts", "SUGGESTED_FROM", _most(SuggestedPage, "lines")),
        ("renderer/api/live-page-asks.ts", "TITLE_CHARS", _most(SuggestedPage, "title")),
        ("renderer/api/live-page-asks.ts", "LINE_CHARS", _most(SuggestionPickedParams, "ask")),
        ("renderer/api/live-page-asks.ts", "LABEL_CHARS", _most_of(SuggestionLabel)),
        ("main/imessage/attachments.ts", "MOST_BYTES", imessage_files.MOST_BYTES),
        ("renderer/store/chat-files.ts", "CHUNK_BYTES", message_files.CHUNK_BYTES),
        ("renderer/app/make/MakeBox.tsx", "MOST_REFERENCES", openai_images.MOST_REFERENCES),
        (
            "renderer/app/make/MakeBox.tsx",
            "MOST_REFERENCE_BYTES",
            openai_images.MOST_REFERENCE_BYTES,
        ),
        (
            "main/project-folders/find.ts",
            "MOST_PROJECT_FOLDERS",
            project_folders.MOST_PROJECT_FOLDERS,
        ),
        ("main/project-folders/find.ts", "LONGEST_NAME", project_folders.LONGEST_NAME),
        ("main/project-folders/find.ts", "LONGEST_PATH", project_folders.LONGEST_PATH),
        ("main/project-folders/find.ts", "LONGEST_BRANCH", project_folders.LONGEST_BRANCH),
        ("main/project-folders/find.ts", "LONGEST_REPO", _most(GitHubOrigin, "repo")),
        ("main/beats.ts", "MAX_DETAIL", desktop_beats.MAX_DETAIL),
        ("main/beats.ts", "MAX_ERROR_DETAIL", desktop_beats.MAX_ERROR_DETAIL),
        ("main/glances/outbox.ts", "MOST_IN_A_BATCH", desktop_glances.MOST_IN_A_BATCH),
        ("main/coding-tool-setup/setup.ts", "MOST_ITEMS", coding_tool_setup.MOST_ITEMS),
        ("main/coding-tool-setup/shortened.ts", "LONGEST", coding_tool_setup.LONGEST_TEXT),
    ],
)
def test_a_desktop_bound_equals_the_engines(path: str, name: str, engine: int) -> None:
    assert _number(path, name) == engine


def test_a_glance_is_cut_where_the_contract_cuts_it() -> None:
    glance = _source("main/glances/watcher.ts")
    for field, spelled in [("app", "200"), ("bundle_id", "300"), ("title", "1_000")]:
        assert int(spelled.replace("_", "")) == _most(Glance, field)
        assert f", {spelled})," in glance
    url = get_args(Glance.model_fields["url"].annotation)[0]
    assert "read.url.length <= 4_096" in glance and _longest(get_args(url)[1].metadata) == 4_096
    assert "cut(read.text, 50_000)" in glance and _most(Glance, "text") == 50_000


def test_the_mac_preview_cap_is_one_value_in_main_and_the_renderer() -> None:
    assert _number("main/mac-files/anywhere.ts", "MOST_PREVIEWED") == _number(
        "renderer/api/mac-file-sources.ts", "MOST_PREVIEWED"
    )


def test_the_mac_commands_tool_bounds_a_command_as_the_contract_does() -> None:
    assert mac_commands.MOST_SECONDS == commands_contract.MOST_SECONDS


def test_a_csv_drop_takes_what_the_rolodex_keeps() -> None:
    assert "max: 5 * 1048576," in _source("renderer/app/connectors/drop-words.ts")
    assert rolodex_uploads.MOST_BYTES == 5 * 1048576


def test_make_takes_the_reference_pictures_the_image_model_takes() -> None:
    assert _words("renderer/app/make/MakeBox.tsx", "REFERENCE_TYPES") == [
        "image/png",
        "image/jpeg",
        "image/webp",
    ]
    assert set(openai_images.REFERENCE_TYPES) == {"image/png", "image/jpeg", "image/webp"}


def test_a_piece_is_titled_by_the_endings_a_published_file_drops() -> None:
    assert _words("renderer/app/make/pieces.ts", "WHOLE_ENDINGS") == [DOC, CANVAS]
    assert published_files.title_of("Plan.doc.md") == "Plan"


def test_settings_names_the_floors_many_people() -> None:
    assert f'"Sends to more than {MANY_PEOPLE} people"' in _source(
        "renderer/app/settings/ReachTab.tsx"
    )


def test_a_spoken_send_reads_the_engines_send_words() -> None:
    say = _source("renderer/store/say.ts")
    assert set(_words("renderer/store/say.ts", "SEND_WORDS")) == app_act_reading._SEND_WORDS  # pyright: ignore[reportPrivateUsage]
    assert set(_words("renderer/store/say.ts", "TAKEN_BACK")) == app_act_reading._NOT  # pyright: ignore[reportPrivateUsage]
    assert f'.includes("{app_act_reading._GO_AHEAD}")' in say  # pyright: ignore[reportPrivateUsage]


def test_a_cloud_path_is_spelled_with_the_engines_home_folder() -> None:
    cloud_path = _source("renderer/lib/cloud-path.ts")
    assert set(_words("renderer/lib/cloud-path.ts", "OWN_FOLDERS")) == OWN_FOLDERS
    on_the_machine = re.search(r"const ON_THE_MACHINE = /(.*)/g;", cloud_path)
    assert on_the_machine
    from atlas import home_paths

    assert on_the_machine.group(1).replace("\\/", "/") == home_paths._ON_THE_MACHINE.pattern  # pyright: ignore[reportPrivateUsage]
    assert OLD_TASK_FOLDER.pattern == r"^/data/tasks/([0-9a-f]{64})/"
    assert "data\\/tasks\\/[0-9a-f]{64}\\/" in cloud_path
    assert published_files._FULL_PATH.pattern == r"^/((?:work|downloads|projects)/.+)$"  # pyright: ignore[reportPrivateUsage]
