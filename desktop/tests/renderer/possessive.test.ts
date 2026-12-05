// A name's possessive, as a custom connector's Manage panel and the consent sheet say it.
import { describe, expect, it } from "vitest";
import { possessive } from "../../src/renderer/lib/words";

describe("a name's possessive", () => {
  it.each([
    ["Dana", "Dana's"],
    ["Sales Tools", "Sales Tools'"],
    ["Partners'", "Partners'"],
    ["McDonald's", "McDonald's"],
    ["McDonald’s", "McDonald’s"],
  ])("%s: %s", (name, said) => {
    expect(possessive(name)).toBe(said);
  });
});
