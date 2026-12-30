// When a thing on the board was made, on the user's own clock.
import { expect, it } from "vitest";
import { whenSaid } from "../../src/renderer/app/work/board/when";

const NOW = Date.UTC(2026, 10, 13, 15, 0);
const HOUR = 3_600_000;

it("is a clock time today, then Yesterday, then the day, with its year in another", () => {
  const said = (at: number) => whenSaid(at, NOW, "America/New_York");
  expect(said(NOW - HOUR)).toBe("9 am");
  expect(said(NOW - 0.5 * HOUR)).toBe("9:30 am");
  expect(said(NOW - 12 * HOUR)).toBe("Yesterday");
  expect(said(Date.UTC(2026, 10, 6, 15))).toBe("Nov 6");
  expect(said(Date.UTC(2025, 10, 6, 15))).toBe("Nov 6, 2025");
});

it("goes by the user's own day, not this computer's", () => {
  // 11 pm on the 12th in New York is already the 13th in Auckland.
  const at = Date.UTC(2026, 10, 13, 4, 0);
  expect(whenSaid(at, NOW, "America/New_York")).toBe("Yesterday");
  expect(whenSaid(at, Date.UTC(2026, 10, 13, 9, 0), "Pacific/Auckland")).toBe("5 pm");
});
