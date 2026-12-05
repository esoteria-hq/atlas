"""The floor for commands on the user's own computer (`RunComputerCommand`): deleting for good,
erasing, throwing away work and changing access are refused whatever the setting or a card says,
and so is code the floor can't read (inline code, a command named by what another prints, an
encoded command), each refusal saying which it was; ordinary work, text written through a heredoc,
and moving files to the Trash, pass to the user's card or Auto Review."""

import pytest

from atlas.tools.action_decision.floor import computer_command_refusal

REFUSED = [
    "rm -rf ~/Documents/old",
    "cd site && rm build.log",
    "find . -name '*.tmp' -delete",
    "find . -name '*.tmp' -exec rm {} +",
    "sudo npm install -g pnpm",
    "chmod 777 ~/.ssh",
    "chown -R me ~/Library",
    "git clean -fdx",
    "git reset --hard HEAD~3",
    "git push --force origin main",
    "diskutil eraseDisk APFS Empty disk2",
    "dd if=/dev/zero of=/dev/disk2",
    "Remove-Item -Recurse C:\\Users\\me\\old",
    "del C:\\Users\\me\\notes.txt",
    "icacls C:\\data /grant Everyone:F",
    "gh repo delete me/site --yes",
    # The name hidden by a path, a backslash or quotes.
    "/bin/rm -rf ~/old",
    "\\rm x",
    "'rm' x",
    '"rm" x',
    "RM -rf x",
    # Behind another command, a shell or eval.
    'sh -c "rm -rf build"',
    "bash -lc 'rm x'",
    "zsh -c 'cd site && rm -rf dist'",
    "eval 'rm -rf ~/old'",
    "ls | xargs rm",
    "ls ~ | xargs -I{} rm {}",
    "command rm x",
    "nohup rm -rf ~/old &",
    "env FOO=1 rm x",
    "env -i rm x",
    "timeout 10 rm -rf x",
    "timeout -s TERM 5 rm x",
    "timeout --signal=TERM 5 rm x",
    "python3 -c 'import os; os.unlink(\"x\")'",
    'node --eval=\'require("fs").unlinkSync("x")\'',
    "x=rm; $x -rf ~",
    'echo "$(rm -rf x)"',
    "`rm x`",
    "(rm x)",
    "ls\nrm x",
    "cmd /c del C:\\x",
    'powershell -Command "Remove-Item C:\\x"',
    "osascript -e 'do shell script \"rm -rf ~/old\"'",
    "find . -exec /bin/rm {} +",
    "find . -execdir rm {} \\;",
    "/usr/bin/find . -delete",
    "rd /s /q C:\\x",
    "Get-ChildItem | Remove-Item",
    "gci | ri",
    # Throwing away uncommitted work.
    "git checkout -- .",
    "git checkout notes.txt",
    "git checkout HEAD src/app.py",
    "git checkout -f main",
    "git checkout .",
    "git restore .",
    "git restore --worktree --staged src",
    "git stash drop",
    "git stash clear",
    "git push origin +main",
    "git -C ~/site reset --hard",
    "git worktree remove --force ../old",
    "git switch --discard-changes main",
    "x=rm; ${x} -rf ~",
    "{ rm x; }",
    "find . -name '*.log' -exec rm {} \\;",
    # A command named by what another prints, or by an alias.
    "$(echo rm) x",
    "alias s=sudo; s ls",
    # Other deletes for good.
    "rsync -a --delete empty/ ~/Documents/",
    "npx rimraf node_modules",
    "tmutil deletelocalsnapshots /",
    # Code perl runs, around or inside an in-place substitution.
    "perl -pi -e 'unlink \"x\"' notes.txt",
    "perl -pi -e 's/x/y/; unlink \"f\"' notes.txt",
    "perl -pi -e 's/x/unlink \"f\"/e' notes.txt",
    "perl -pi -e 's/x/@{[unlink \"f\"]}/' notes.txt",
    "perl -pi -e 's/x/${\\ unlink \"f\"}/' notes.txt",
    "perl -pe 's/(?{unlink \"f\"})//' notes.txt",
    "perl -MFile::Path=rmtree -pi -e 's/x/y/' notes.txt",
    "perl -e 'system(\"rm -rf ~/old\")'",
]
ALLOWED = [
    "npm install --save-dev prettier",
    "brew install jq",
    "python3 scripts/tidy.py --dry-run",
    "git status && git commit -am 'Fix typo'",
    "mv ~/Desktop/old.pdf ~/.Trash/",
    "trash ~/Desktop/old.pdf",
    "Get-ChildItem C:\\Users\\me\\Downloads",
    "echo removed > notes.txt",
    "npm run format",
    # The words only mentioned, not run.
    'git commit -am "Fix the del key"',
    'git commit -m "docs: explain sudo setup"',
    "grep -rn rm src",
    "echo 'rm -rf is dangerous'",
    "ls ~/rm-notes",
    "cat chmod-guide.md",
    # Git that keeps the work.
    "git checkout -b fix",
    "git checkout -b fix main",
    "git restore --staged src/app.py",
    "git stash",
    "git stash pop",
    "git push origin main",
    "rsync -a ~/site/ backup/",
    "npx prettier --write .",
    "tmutil listbackups",
    "awk '{print $1}' log.txt",
    'echo "${HOME}"',
    "git switch main",
    # An in-place substitution, as sed -i makes one.
    "cd ~/code/demo-billing && perl -pi -e 's/\\bbiling\\b/billing/g' README.md",
    "perl -i.bak -pe 's|v1|v2|' config.txt",
    "perl -pi -e 's/colour/color/gi' a.md b.md",
    "perl -pie 's/x/y/' notes.txt",
    "perl scripts/tidy.pl --dry-run",
    "perl -pi -e 'tr/a-z/A-Z/' notes.txt",
    # A heredoc's body is text the command reads, not commands.
    "cat > README.md <<'EOF'\n# Setup\nsudo is not needed.\nEOF",
    "git commit -F - <<EOF\nrm stale fixtures\nEOF",
    "git commit -m \"$(cat <<'EOF'\nrm the old cache\nEOF\n)\"",
    "cat <<-EOF > notes.md\n\trm is a word here\n\tEOF\nls",
    "cat - <<A > notes.md <<B\nrm a\nA\nsudo b\nB",
    "cat <<EOF > notes.md\nrm stays text, with no closing line",
    # A quoted delimiter, whole or in part, keeps `$(…)` and backticks in the body as text.
    "cat <<'EOF'\n$(rm -rf ~)\nEOF",
    'cat <<"EOF"\n$(rm -rf ~)\nEOF',
    "cat <<\\EOF\n`rm -rf ~`\nEOF",
    'cat <<E"OF"\n$(rm -rf ~)\nEOF',
]


# Refused because the floor can't read what the code does, not because it saw a delete.
UNREADABLE = [
    "python3 -c 'import os; os.unlink(\"x\")'",
    "python -c 'print(1)'",
    'node --eval=\'require("fs").unlinkSync("x")\'',
    "ruby -e 'puts 1'",
    "$(echo rm) x",
    "perl -e 'system(\"rm -rf ~/old\")'",
    "perl -pi -e 's/x/unlink \"f\"/e' notes.txt",
    "perl -MFile::Path=rmtree -pi -e 's/x/y/' notes.txt",
    "powershell -EncodedCommand ZQBjAGgAbwA=",
    "env -S 'rm x'",
    "sh -c \"python3 -c 'print(1)'\"",
]
# Refused because the floor read a command that deletes, erases, discards or changes access, even
# beside code it can't read.
DESTRUCTIVE = [
    "rm -rf ~/Documents/old",
    "git reset --hard HEAD~3",
    "x=rm; $x -rf ~",
    "chmod 777 ~/.ssh",
    "gh repo delete me/site --yes",
    "find . -name '*.tmp' -delete",
    "python3 -c 'print(1)'; rm x",
    # A shell, or osascript, reads its heredoc as commands, whatever its delimiter.
    "bash <<EOF\nrm -rf x\nEOF",
    "sh <<'EOF'\nrm -rf x\nEOF",
    "osascript <<'EOF'\ndo shell script \"rm -rf ~/old\"\nEOF",
    # An unquoted delimiter still runs the body's `$(…)` and backticks.
    "cat <<EOF\n$(rm -rf ~)\nEOF",
    "cat <<EOF\n`rm -rf ~`\nEOF",
    "cat - <<A <<B\ntext\nA\n$(rm x)\nB",
    # The lines after the body are commands again.
    "cat <<EOF > notes.md\ntext\nEOF\nrm -rf x",
    "cat <<-EOF > notes.md\n\ttext\n\tEOF\nrm -rf x",
    # Where `<<` opens no heredoc: a comment, a shift in arithmetic, a here-string.
    "ls # see <<EOF\nrm -rf x",
    "echo $((1 << 2))\nrm -rf x",
    "cat <<< EOF\nrm -rf x",
]


@pytest.mark.parametrize("command", REFUSED)
def test_deleting_erasing_or_changing_access_is_refused(command: str) -> None:
    assert computer_command_refusal(command) is not None


@pytest.mark.parametrize("command", UNREADABLE)
def test_code_the_floor_cant_read_is_refused_as_that(command: str) -> None:
    assert computer_command_refusal(command) == "unreadable_code"


@pytest.mark.parametrize("command", DESTRUCTIVE)
def test_a_command_that_destroys_is_refused_as_that(command: str) -> None:
    assert computer_command_refusal(command) == "destructive"


@pytest.mark.parametrize("command", ALLOWED)
def test_ordinary_work_and_the_trash_pass(command: str) -> None:
    assert computer_command_refusal(command) is None
