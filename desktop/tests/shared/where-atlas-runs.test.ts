// Whether an Atlas at an address runs on this computer, as the desktop tells it: exactly as atlas
// connect, install.sh and install.ps1 tell it, by the shared examples
// (tests/this_computer_addresses.json, which tests/test_this_computer_addresses.py holds them to).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, test } from "vitest";
import { onThisComputer } from "../../src/shared/where-atlas-runs";

interface Example {
  address: string;
  kind: string;
}

const examples = JSON.parse(
  readFileSync(resolve(__dirname, "../../../tests/this_computer_addresses.json"), "utf8"),
) as { this_computer: Example[]; elsewhere: Example[] };

describe("an Atlas on this computer", () => {
  test.each(examples.this_computer)("$address ($kind) is", ({ address }) => {
    expect(onThisComputer(address)).toBe(true);
  });

  test.each(examples.elsewhere)("$address ($kind) isn't", ({ address }) => {
    expect(onThisComputer(address)).toBe(false);
  });
});
