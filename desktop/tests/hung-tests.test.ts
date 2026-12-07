// A Mac run whose only failures are tests that ran out their time runs those files once more
// (scripts/hung-tests.mjs); anything else fails the run as it is.
import { describe, expect, it } from "vitest";
import { hungFiles } from "../scripts/hung-tests.mjs";

const HUNG = [
  "::group::tests/main/self-hosting-esoteria-apps.test.ts:",
  "(pass) Esoteria's desktop apps a build carries > give the installer nothing from IDs [48.99ms]",
  "(fail) Esoteria's desktop apps a build carries > give the installer nothing from a build with none [5001.28ms]",
  "  ^ this test timed out after 5000ms.",
  "::endgroup::",
  "",
  "::group::tests/main/coding-jobs-project.test.ts:",
  "(fail) a Project folder job's push on this Mac > pushes the Work branch [30009.19ms]",
  "  ^ this test timed out after 30000ms.",
  "::endgroup::",
];

function run(...body: string[]) {
  return [
    ...body,
    "",
    " 4977 pass",
    ` ${body.filter((line) => line.startsWith("(fail)")).length} fail`,
    "Ran 4979 tests across 440 files. [337.89s]",
  ].join("\n");
}

describe("the tests a Mac runs once more", () => {
  it("are the files of tests that ran out their time, each once", () => {
    expect(hungFiles(run(...HUNG))).toEqual([
      "tests/main/self-hosting-esoteria-apps.test.ts",
      "tests/main/coding-jobs-project.test.ts",
    ]);
  });

  it("are read past Bun's list of the failures again at the end", () => {
    const listed = [
      ...HUNG,
      "",
      "2 tests failed:",
      "(fail) Esoteria's desktop apps a build carries > give the installer nothing from a build with none [5001.28ms]",
      "  ^ this test timed out after 5000ms.",
      "(fail) a Project folder job's push on this Mac > pushes the Work branch [30009.19ms]",
      "  ^ this test timed out after 30000ms.",
    ];
    const output = [
      ...listed,
      "",
      " 4977 pass",
      " 2 fail",
      "Ran 4979 tests across 440 files.",
    ].join("\n");

    expect(hungFiles(output)).toEqual([
      "tests/main/self-hosting-esoteria-apps.test.ts",
      "tests/main/coding-jobs-project.test.ts",
    ]);
  });

  it("are found under a file named as a log shows it, or with no group at all", () => {
    const shown = run(
      "##[group]tests/main/a.test.ts:",
      "(fail) a > hangs [5001.00ms]",
      "  ^ this test timed out after 5000ms.",
      "tests/main/b.test.ts:",
      "(fail) b > hangs [5001.00ms]",
      "  ^ this test timed out after 5000ms.",
    );

    expect(hungFiles(shown)).toEqual(["tests/main/a.test.ts", "tests/main/b.test.ts"]);
  });

  it("are none when any test failed another way", () => {
    expect(
      hungFiles(
        run(
          ...HUNG,
          "tests/main/other.test.ts:",
          "error: expect(received).toBe(expected)",
          "(fail) other > answers [0.27ms]",
        ),
      ),
    ).toBeNull();
  });

  it("are none when the count of failures is more than the tests that ran out their time", () => {
    const output = [...HUNG, "", " 4977 pass", " 3 fail"].join("\n");

    expect(hungFiles(output)).toBeNull();
  });

  it("are none when an error came between tests", () => {
    expect(hungFiles([...HUNG, "", " 4977 pass", " 2 fail", " 1 error"].join("\n"))).toBeNull();
  });

  it("are none when nothing failed or the run never said", () => {
    expect(hungFiles(run())).toBeNull();
    expect(hungFiles(HUNG.join("\n"))).toBeNull();
  });
});
