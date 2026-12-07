"""check_changes fails a change to a prompt's words that leaves the prompt's sources file
(`atlas/harness/*_prompt_sources.md`, which names its modules on its `Prompt modules:` line)
untouched, and lets through one that records it, a change to a prompt module's code alone, and
one to its docstrings or comments."""

from pathlib import Path

import pytest
from check_changes import problems

from tests.scripts.test_check_changes import repo_on_main, write

SOURCES = "atlas/harness/chat_prompt_sources.md"
MODULE = "atlas/harness/chat_sections.py"
ON_MAIN = {
    SOURCES: "# The chat prompt\n\nPrompt modules: `chat_sections.py`, `chat_instructions.py`.\n",
    MODULE: 'SAFETY = "Never send without a yes."\n\n\ndef rules() -> str:\n    return SAFETY\n',
    "atlas/harness/chat_instructions.py": 'OPENING = "You are Atlas."\n',
}
UNRECORDED = (
    f"{MODULE}:1: changes the words of a run's prompt: record what changed and why in {SOURCES}"
)


def test_new_prompt_words_with_no_record_in_its_sources_file_fail(tmp_path: Path) -> None:
    repo_on_main(tmp_path, ON_MAIN)
    write(tmp_path, MODULE, 'SAFETY = "Never send anything without a yes."\n')
    assert problems(tmp_path) == [UNRECORDED]


def test_new_prompt_words_recorded_in_its_sources_file_pass(tmp_path: Path) -> None:
    repo_on_main(tmp_path, ON_MAIN)
    write(tmp_path, MODULE, 'SAFETY = "Never send anything without a yes."\n')
    write(tmp_path, SOURCES, ON_MAIN[SOURCES] + "\n- Safety: says anything (why).\n")
    assert problems(tmp_path) == []


def test_a_prompt_modules_code_alone_needs_no_record(tmp_path: Path) -> None:
    repo_on_main(tmp_path, ON_MAIN)
    write(tmp_path, MODULE, ON_MAIN[MODULE].replace("def rules()", "def safety_rules()"))
    assert problems(tmp_path) == []


def test_quoted_words_in_a_docstring_or_comment_need_no_record(tmp_path: Path) -> None:
    documented = (
        'def rules() -> str:\n    """The safety rules,\n'
        '    or "" with none."""\n    return SAFETY\n'
    )
    repo_on_main(tmp_path, {**ON_MAIN, MODULE: documented})
    write(
        tmp_path,
        MODULE,
        documented.replace('or "" with none', 'or "" when the user set "no rules"')
        + '\n\n# Kept short: "fewer words" read better.\n',
    )
    assert problems(tmp_path) == []


def test_new_words_inside_a_prompt_string_in_code_fail(tmp_path: Path) -> None:
    prompt = (
        'def rules() -> str:\n    """The safety rules."""\n'
        '    return """Ask first.\nNever send without a yes."""\n'
    )
    repo_on_main(tmp_path, {**ON_MAIN, MODULE: prompt})
    write(tmp_path, MODULE, prompt.replace("Never send", "Never send anything"))
    assert problems(tmp_path) == [UNRECORDED.replace(f"{MODULE}:1:", f"{MODULE}:4:")]


def test_a_module_no_sources_file_names_needs_no_record(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {**ON_MAIN, "atlas/harness/prompt.py": 'X = "Old words here."\n'})
    write(tmp_path, "atlas/harness/prompt.py", 'X = "New words here."\n')
    assert problems(tmp_path) == []


def test_a_sources_file_naming_a_module_that_is_gone_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, ON_MAIN)
    write(tmp_path, SOURCES, ON_MAIN[SOURCES].replace("chat_instructions", "chat_words"))
    assert problems(tmp_path) == [
        f"{SOURCES}:3: names `chat_words.py` on its Prompt modules line, which is not in "
        "atlas/harness/: name the module whose words this file records"
    ]


def test_a_comment_between_the_pieces_of_a_split_prompt_string_needs_no_record(
    tmp_path: Path,
) -> None:
    split = 'X = (\n    "Ask first. "\n    # keep "short words"\n    "Never send."\n)\n'
    repo_on_main(tmp_path, {**ON_MAIN, MODULE: split})
    write(tmp_path, MODULE, split.replace('"short words"', '"fewer words"'))
    assert problems(tmp_path) == []


def test_a_space_in_a_strings_source_but_not_its_text_needs_no_record(tmp_path: Path) -> None:
    keys = 'X = ("ab"\n     "cd")\nY = f"{a + b}"\n'
    repo_on_main(tmp_path, {**ON_MAIN, MODULE: keys})
    write(tmp_path, MODULE, keys.replace('"cd"', '"ce"').replace("a + b", "a + c"))
    assert problems(tmp_path) == []


def test_a_comment_or_docstring_in_a_module_that_does_not_parse_needs_no_record(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, ON_MAIN)
    write(
        tmp_path,
        MODULE,
        ON_MAIN[MODULE]
        + '\n\n# Kept short: "fewer words" read better.\n'
        + '"""Rules "the user" set."""\n'
        + "def half_written(\n",
    )
    assert problems(tmp_path) == []


def test_a_prompt_module_that_is_not_utf8_stops_the_check(tmp_path: Path) -> None:
    repo_on_main(tmp_path, ON_MAIN)
    (tmp_path / MODULE).write_bytes(b'SAFETY = "Never send without a yes \xff."\n')
    with pytest.raises(UnicodeDecodeError):
        problems(tmp_path)
