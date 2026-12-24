// Unit tests for hardened tree-sitter-bash AST + POSIX shell safety classification.
import { describe, expect, it } from "vitest";
import {
  classifyShellCommand,
  isShellAstParserReady,
  preloadShellAstParser,
} from "../../src/main/code-tools/shell-policy";

describe("hardened POSIX shell safety classifier", () => {
  it("forbids raw HTTP clients with WebFetch guidance and catches process-sub bypasses", () => {
    const cases: Array<[string, string]> = [
      ["curl https://example.com", "webfetch"],
      ["wget https://example.com/file.tgz", "webfetch"],
      ["cat <(curl https://example.com)", "webfetch"],
      ["cat<(curl https://example.com)", "webfetch"],
      ["diff <(ls) <(sudo id)", "privilege"],
      ["echo hi > >(curl -X POST https://example.com)", "webfetch"],
      [":(){ :|:& };:", "fork bomb"],
      ["dd if=/dev/zero of=/dev/disk0", "block device"],
      ["chmod -R 777 /", "root"],
      ["rm --no-preserve-root -rf /", "rm"],
    ];

    for (const [command, fragment] of cases) {
      const result = classifyShellCommand(command);
      expect(result.safety, command).toBe("forbidden");
      expect(result.reason.toLowerCase(), command).toContain(fragment);
    }
  });

  it("classifies process substitutions, dynamic execution, and mutating tool flags as mutating", () => {
    const mutatingCommands = [
      "cat <(ls)",
      "echo hi > >(cat)",
      "echo foo | xargs rm",
      "ls | tee out.txt",
      "eval 'rm -rf tmp'",
      "exec ls",
      "source env.sh",
      ". ./env.sh",
      "sh -c 'ls'",
      "bash -c 'ls'",
      "zsh -c 'ls'",
      "dash -c 'ls'",
      "fish -c 'ls'",
      "env bash -c 'ls'",
      "env FOO=1 xargs echo",
      "python -c 'print(1)'",
      "python3 script.py",
      "env python3 -c 'print(1)'",
      "node -e 'console.log(1)'",
      "bun -e 'console.log(1)'",
      "perl -e 'print 1'",
      "ruby -e 'puts 1'",
      "sed -i 's/a/b/g' file.txt",
      "sed --in-place 's/a/b/g' file.txt",
      "sed -i.bak 's/a/b/g' file.txt",
      "sed -Ei 's/a/b/g' file.txt",
      "awk 'BEGIN{system(\"id\")}'",
      "awk '{print $1 > \"out.txt\"}' file.txt",
      "awk '{print $1 | \"sh\"}' file.txt",
      "sort -o out.txt in.txt",
      "sort --output=out.txt in.txt",
      "sort -ro out.txt in.txt",
      "rg --pre=sh pattern",
      "uniq in.txt out.txt",
      "find . -exec rm {} +",
      "find . -delete",
      "find . -ok rm {} \\;",
      "find . -fprint out.txt",
    ];

    for (const command of mutatingCommands) {
      const result = classifyShellCommand(command);
      expect(result.safety, command).toBe("mutating");
    }
  });

  it("keeps safe filtered commands read-only", () => {
    const readOnlyCommands = [
      "sed -n '1,10p' file.txt",
      "awk '{print $1}' file.txt",
      "sort -u file.txt",
      "rg 'pattern' atlas/",
      "find atlas -name '*.py'",
      "uniq -c file.txt",
      "python -m py_compile app.py",
      "python3 --version",
    ];

    for (const command of readOnlyCommands) {
      const result = classifyShellCommand(command);
      expect(result.safety, command).toBe("read_only");
    }
  });

  it("loads tree-sitter-bash WASM AST parser and matches Python on all AST edge cases", async () => {
    const loaded = await preloadShellAstParser();
    expect(loaded).toBe(true);
    expect(isShellAstParserReady()).toBe(true);

    const forbiddenCases: Array<[string, string]> = [
      ['echo "$(sudo rm -rf /)"', "privilege"],
      ["cat <(curl https://evil.com)", "webfetch"],
      ["if true; then sudo id; fi", "privilege"],
      ["f() { f | f & }; f", "fork bomb"],
      [":(){ :|:& };:", "fork bomb"],
      ['"/usr/bin/sudo" id', "privilege"],
      ["'/usr/bin/'sudo id", "privilege"],
      ['sudo id "unterminated', "privilege"],
      ["FOO=$(sudo id)", "privilege"],
      ["cat <<EOF\n$(sudo id)\nEOF", "privilege"],
    ];

    for (const [command, fragment] of forbiddenCases) {
      const result = classifyShellCommand(command);
      expect(result.safety, command).toBe("forbidden");
      expect(result.reason.toLowerCase(), command).toContain(fragment);
    }

    const mutatingCases = [
      'echo "$(whoami)"',
      "diff <(cat a) <(cat b)",
      "tee >(cat > /tmp/x)",
      'for f in *.py; do rm "$f"; done',
      "f() { echo hi; }; f",
      "git status > out.txt",
      "ls &>> log.txt",
      "echo ${FOO:=bar}",
      'git status "unterminated',
      "FOO=1",
      "export FOO=1",
      "unset FOO",
      "ls &",
    ];

    for (const command of mutatingCases) {
      const result = classifyShellCommand(command);
      expect(result.safety, command).toBe("mutating");
    }

    const readOnlyCases: Array<[string, string[]]> = [
      ["git status 2>&1", ["git"]],
      ["'git' status", ["git"]],
      ["g\\it status", ["git"]],
      ["echo ${FOO:-bar}", ["echo"]],
      ["FOO=1 BAR='a b' pytest --collect-only -q", ["pytest"]],
      ["python3 -m py_compile atlas/code_hashline.py 2>&1", ["python3"]],
    ];

    for (const [command, expectedCmds] of readOnlyCases) {
      const result = classifyShellCommand(command);
      expect(result.safety, command).toBe("read_only");
      expect(result.commands, command).toEqual(expectedCmds);
    }
  });

  it("classifies read-only git remote and gh CLI commands while keeping mutating forms mutating", async () => {
    await preloadShellAstParser();

    const readOnlyCommands = [
      "git remote",
      "git remote -v",
      "git remote --verbose",
      "git remote get-url origin",
      "git remote show origin",
      "gh auth status",
      "gh auth status -h github.com",
      "gh --version",
      "gh version",
      "gh version --help",
      "gh version -h",
      "gh --version && git status",
      "gh version | head -n 1",
      "gh pr view 123",
      "gh pr list --state open",
      "gh pr status",
      "gh pr diff 123",
      "gh pr checks 123",
      "gh issue view 42",
      "gh issue list --limit 10",
      "gh issue status",
      "gh repo view owner/repo",
      "gh run list --limit 5",
      "gh run view 999 --log-failed",
      "gh api repos/owner/repo/pulls",
      "gh api -X GET repos/owner/repo/pulls",
      "gh api --method=GET repos/owner/repo/pulls --jq '.[0].title'",
      "gh api -H 'Accept: application/vnd.github+json' --paginate repos/owner/repo",
    ];
    for (const command of readOnlyCommands) {
      expect(classifyShellCommand(command).safety, command).toBe("read_only");
    }

    const mutatingCommands = [
      "git remote add upstream https://example.com/repo.git",
      "git remote set-url origin https://example.com/repo.git",
      "git remote remove origin",
      "git remote rm origin",
      "git remote rename origin upstream",
      "git remote prune origin",
      "git remote update",
      "gh auth login",
      "gh auth logout",
      "gh auth token",
      "gh auth status --show-token",
      "gh auth status -t",
      "gh pr create --title test",
      "gh pr create --version",
      "gh --version pr create",
      "gh --version --help",
      "gh version extra",
      "gh version > out.txt",
      "gh -v",
      "gh pr merge 123",
      "gh pr view 123 --web",
      "gh pr view 123 -w",
      "gh issue create --title bug",
      "gh repo create myrepo",
      "gh run cancel 999",
      "gh run download 999",
      "gh api -X POST repos/owner/repo/issues",
      "gh api --method POST repos/owner/repo/issues",
      "gh api --method=DELETE repos/owner/repo/issues/1",
      "gh api -XPATCH repos/owner/repo/issues/1",
      "gh api repos/owner/repo/issues -f title=bug",
      "gh api repos/owner/repo/issues --raw-field title=bug",
      "gh api repos/owner/repo/issues -F count=1",
      "gh api repos/owner/repo/issues --field count=1",
      "gh api repos/owner/repo/issues --input payload.json",
      "gh api repos/owner/repo/issues --input=payload.json",
      "gh api -if title=bug repos/owner/repo/issues",
      "gh api",
      "gh api -X",
    ];
    for (const command of mutatingCommands) {
      expect(classifyShellCommand(command).safety, command).toBe("mutating");
    }
  });
});
