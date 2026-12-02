// Which addresses the Mac connects to for the cloud computer: exactly the public ones in the
// shared examples (cloud_computer/tests/public_addresses.json), which the cloud computer's own
// public_address.py passes too.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, test } from "vitest";
import { isPublicAddress } from "../../src/main/mac-route/public-address";

interface Example {
  address: string;
  kind: string;
}

const examples = JSON.parse(
  readFileSync(resolve(__dirname, "../../../cloud_computer/tests/public_addresses.json"), "utf8"),
) as { public: Example[]; refused: Example[] };

describe("a public address", () => {
  test.each(examples.public)("$address ($kind) is taken", ({ address }) => {
    expect(isPublicAddress(address)).toBe(true);
  });

  test.each(examples.refused)("$address ($kind) is refused", ({ address }) => {
    expect(isPublicAddress(address)).toBe(false);
  });
});
