// Which pictures a coding job's turn summary names, against the cloud computer's shared cases
// (cloud_computer/tests/picture_names.json).
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterEach, describe, expect, test } from "vitest";
import { namedIn } from "../../src/main/coding-jobs/progress";

type Case = { summary: string; name: string; named: boolean };

const CASES = (
  JSON.parse(
    readFileSync(resolve(__dirname, "../../../cloud_computer/tests/picture_names.json"), "utf8"),
  ) as { cases: Case[] }
).cases;

const repositories: string[] = [];
afterEach(() => {
  for (const each of repositories.splice(0)) rmSync(each, { recursive: true, force: true });
});

describe("a summary names a picture by its whole file name", () => {
  test.each(CASES)("$name in $summary", ({ summary, name, named }) => {
    const repository = mkdtempSync(join(tmpdir(), "atlas-picture-names-"));
    repositories.push(repository);
    mkdirSync(join(repository, "atlas-artifacts"));
    writeFileSync(join(repository, "atlas-artifacts", name), "png");

    expect(
      namedIn(repository, summary, []),
      "change progress.ts and cloud_computer/coding_pictures.py together, and" +
        " cloud_computer/tests/picture_names.json with them: both sides pass that file",
    ).toEqual(named ? [name] : []);
  });
});
