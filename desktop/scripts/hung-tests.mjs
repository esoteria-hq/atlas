// The test files whose every failure in a `bun test` run's output was a test running out its time,
// for scripts/test.mjs to run once more on a Mac. There Bun sometimes never reports that a program
// a test started has ended: about one start in 5,000, the program gone from the machine three
// seconds later and Bun still waiting, on every Bun from the last release to today's canary
// (https://github.com/oven-sh/bun/issues/45483: under `bun test` on macOS a child's exit and close
// can come before spawn() returns, so no listener hears them; docs/flaky-tests.md). Any other
// failure, or an error outside a test, runs nothing again.

// A file's name, as Bun prints it in GitHub Actions (`::group::`, which the log shows as
// `##[group]`) or elsewhere.
const FILE = /^(?:::group::|##\[group\])?(tests\/\S+\.tsx?):$/;
const FAILED = /^\(fail\) /;
const TIMED_OUT = /^\s*\^ this test timed out after \d+ms\.$/;
// Bun lists the failures again under this line, with no file over them.
const SUMMARY = /^\d+ tests? failed:$/;
const FAIL_COUNT = /^\s*(\d+) fail$/;
const ERROR_COUNT = /^\s*(\d+) errors?$/;

/** The files of the tests that ran out their time, each once; null when anything else failed or
 * the output doesn't say how many failed. */
export function hungFiles(output) {
  const lines = output.split(/\r?\n/);
  const files = new Set();
  let file = null;
  let hung = 0;
  let failed = null;
  let listed = false;
  for (const [at, line] of lines.entries()) {
    const counted = FAIL_COUNT.exec(line);
    if (counted) failed = Number(counted[1]);
    if (ERROR_COUNT.test(line) && Number(ERROR_COUNT.exec(line)[1]) > 0) return null;
    if (SUMMARY.test(line)) listed = true;
    if (listed) continue;
    const named = FILE.exec(line);
    if (named) file = named[1];
    else if (FAILED.test(line)) {
      if (file === null || !TIMED_OUT.test(lines[at + 1] ?? "")) return null;
      hung += 1;
      files.add(file);
    }
  }
  return failed !== null && failed > 0 && failed === hung ? [...files] : null;
}
