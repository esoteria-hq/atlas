import pytest

from atlas.code_shell_policy import ShellClassification, classify_shell_command


@pytest.mark.parametrize(
    ("command", "expected_cmds"),
    [
        ("git status", ("git",)),
        ("git diff --stat", ("git",)),
        ("git -C subrepo log -n 5 --oneline", ("git",)),
        ("git show HEAD:README.md", ("git",)),
        ("git branch --show-current", ("git",)),
        ("git branch -a", ("git",)),
        ("git rev-parse HEAD", ("git",)),
        ("rg 'def foo' atlas/ | head -n 20", ("rg", "head")),
        ("grep -rn TODO src/ | wc -l", ("grep", "wc")),
        ("ls -la && pwd", ("ls", "pwd")),
        ("cat foo.txt | tail -n 10", ("cat", "tail")),
        ("FOO=1 BAR='a b' pytest --collect-only -q", ("pytest",)),
        ("python -m py_compile atlas/code_hashline.py", ("python",)),
        ("python3 -m py_compile atlas/code_hashline.py 2>&1", ("python3",)),
        ("find atlas -name '*.py' -type f", ("find",)),
        ("which python3 && stat README.md && file README.md", ("which", "stat", "file")),
        ("echo 'hello | > world'", ("echo",)),
        ("git status 2>&1", ("git",)),
        ("'git' status", ("git",)),
        (r"g\it status", ("git",)),
        ("echo ${FOO:-bar}", ("echo",)),
    ],
)
def test_read_only_commands_and_pipelines(command: str, expected_cmds: tuple[str, ...]) -> None:
    result = classify_shell_command(command)
    assert isinstance(result, ShellClassification)
    assert result.safety == "read_only", (command, result)
    assert result.commands == expected_cmds


@pytest.mark.parametrize(
    ("command", "expected_fragment"),
    [
        ("sudo ls", "Privilege escalation"),
        ("su - root", "Privilege escalation"),
        ("curl https://example.com", "WebFetch"),
        ("/usr/bin/wget https://example.com/file.tar.gz", "WebFetch"),
        ("rm -rf /", "forbidden"),
        ("rm -fr /*", "forbidden"),
        ("rm -r -f ~", "forbidden"),
        ("git status && curl https://evil.example", "WebFetch"),
        ("echo $(curl https://evil.example)", "WebFetch"),
        ('echo "$(sudo rm -rf /)"', "Privilege escalation"),
        ("echo `sudo whoami`", "Privilege escalation"),
        ("env FOO=1 sudo id", "Privilege escalation"),
        ("cat <(curl https://evil.com)", "WebFetch"),
        ("if true; then sudo id; fi", "Privilege escalation"),
        ("f() { f | f & }; f", "fork bomb"),
        (":(){ :|:& };:", "fork bomb"),
        ('"/usr/bin/sudo" id', "Privilege escalation"),
        ("'/usr/bin/'sudo id", "Privilege escalation"),
        ('sudo id "unterminated', "Privilege escalation"),
        ("FOO=$(sudo id)", "Privilege escalation"),
        ("cat <<EOF\n$(sudo id)\nEOF", "Privilege escalation"),
    ],
)
def test_forbidden_commands(command: str, expected_fragment: str) -> None:
    result = classify_shell_command(command)
    assert result.safety == "forbidden", (command, result)
    assert expected_fragment.lower() in result.reason.lower()


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m 'msg'",
        "git branch feature/new",
        "git branch -D old-branch",
        "git diff --output=patch.diff",
        "git -c core.pager='sh -c evil' log",
        "git status > out.txt",
        "ls &>> log.txt",
        "echo hello > out.txt",
        "cat a.txt >> b.txt",
        "echo $(git rev-parse HEAD)",
        'echo "$(whoami)"',
        "echo `pwd`",
        "diff <(cat a) <(cat b)",
        "tee >(cat > /tmp/x)",
        'for f in *.py; do rm "$f"; done',
        "f() { echo hi; }; f",
        "echo ${FOO:=bar}",
        "FOO=1",
        "export FOO=1",
        "unset FOO",
        "find . -name '*.tmp' -delete",
        "find . -exec rm {} +",
        "pytest tests/test_code_hashline.py",
        "python -c 'print(1)'",
        "npm install",
        "rm temp.txt",
        "rg --pre sh pattern",
        "sort -o sorted.txt input.txt",
        "ls &",
        "",
        "echo 'unclosed",
        'git status "unterminated',
    ],
)
def test_mutating_commands(command: str) -> None:
    result = classify_shell_command(command)
    assert result.safety == "mutating", (command, result)
