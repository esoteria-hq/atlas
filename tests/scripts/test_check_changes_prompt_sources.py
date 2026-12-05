"""check_changes fails a change to a prompt's words that leaves the prompt's sources file
(`atlas/harness/*_prompt_sources.md`, which names its modules on its `Prompt modules:` line)
untouched, and lets through one that records it, and a change to a prompt module's code alone."""

from pathlib import Path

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
