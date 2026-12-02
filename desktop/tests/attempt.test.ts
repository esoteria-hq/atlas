// attempt(): a promise's result as a value.
import { describe, expect, it } from "vitest";
import { attempt } from "../src/renderer/lib/attempt";

describe("attempt", () => {
  it("gives a kept promise's value", async () => {
    expect(await attempt(Promise.resolve(3))).toEqual({ ok: true, value: 3 });
  });

  it("gives a refused promise's error without rejecting", async () => {
    const error = new Error("refused");
    expect(await attempt(Promise.reject(error))).toEqual({ ok: false, error });
  });
});
