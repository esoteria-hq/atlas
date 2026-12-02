// An answer as Tab types it and Copy copies it: the capsule shows markdown, an email gets words.
import { describe, expect, it } from "vitest";
import { plainText } from "../../src/shared/plain-text";

describe("an answer's plain text", () => {
  it("drops emphasis, code and heading marks, keeping the words and the lists", () => {
    expect(
      plainText(
        "## Next steps\n\n**Thursday** works, and _so_ does `3pm`.\n\n- Send the deck\n* Book the room\n1. Confirm",
      ),
    ).toBe(
      "Next steps\n\nThursday works, and so does 3pm.\n\n- Send the deck\n- Book the room\n1. Confirm",
    );
  });

  it("writes a link as its words and its address, or the address alone when they match", () => {
    expect(plainText("See [the pricing page](https://acme.com/pricing).")).toBe(
      "See the pricing page (https://acme.com/pricing).",
    );
    expect(plainText("[https://acme.com](https://acme.com)")).toBe("https://acme.com");
  });

  it("leaves text with no markdown exactly as it was", () => {
    const email = "Hi Sam,\n\nThursday at 2 works for me.\n\nVivek";
    expect(plainText(email)).toBe(email);
    expect(plainText("2 * 3 = 6, and snake_case_names stay")).toBe(
      "2 * 3 = 6, and snake_case_names stay",
    );
  });
});
