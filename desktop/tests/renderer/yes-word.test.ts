// A yes word under way, gone through or not, as Home's results and a card from an engine older
// than `outcome` say it, with the engine's tables of the words that break the rule (`YES_FORMS`).
import { describe, expect, it } from "vitest";
import { notThrough, underWay, wentThrough } from "../../src/shared/yes-word";

describe("a yes word gone through or not", () => {
  it.each([
    ["Book", "Booked", "Didn't book"],
    ["Update", "Updated", "Didn't update"],
    ["Buy", "Bought", "Didn't buy"],
    ["Spend credits", "Spent credits", "Didn't spend credits"],
    ["Add to note", "Added to note", "Didn't add to note"],
    ["Cancel meeting", "Cancelled meeting", "Didn't cancel meeting"],
    ["Pay and start", "Paid", "Didn't pay"],
    ["Apply", "Applied", "Didn't apply"],
  ])("%s: %s, %s", (yes, went, not) => {
    expect(wentThrough(yes)).toBe(went);
    expect(notThrough(yes)).toBe(not);
  });
});

it("each yes word reads under way in plain words", () => {
  expect(underWay("Book")).toBe("Booking");
  expect(underWay("Maybe")).toBe("Saying maybe");
  expect(underWay("Cancel meeting")).toBe("Cancelling meeting");
  expect(underWay("Update")).toBe("Updating");
});
