// A time of day reads one way on every screen: the toast, the brief's time field, Calendar, Routines.
import { expect, it } from "vitest";
import { clockWords } from "../../src/shared/clock-words";

it("says the hour, its minutes only when it has some, and midnight by name", () => {
  expect(clockWords(8, 0)).toBe("8 am");
  expect(clockWords(14, 30)).toBe("2:30 pm");
  expect(clockWords(12, 0)).toBe("12 pm");
  expect(clockWords(0, 30)).toBe("12:30 am");
  expect(clockWords(0, 0)).toBe("midnight");
});
