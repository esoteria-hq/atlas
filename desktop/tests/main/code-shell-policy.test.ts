// Unit tests for hardened POSIX shell safety classification (Python/TypeScript parity).
import { describe, expect, it } from "vitest";
import { classifyShellCommand } from "../../src/main/code-tools/shell-policy";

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
});
