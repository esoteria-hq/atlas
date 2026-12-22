// A time as the user types it.
import { describe, expect, it } from "vitest";
import { lengthSaid, timeAt, timeSaid, timeTyped } from "../../src/renderer/lib/time-typed";

describe("a time typed", () => {
  it.each([
    ["9", "09:00"],
    ["9am", "09:00"],
    ["9:30 PM", "21:30"],
    ["9.30pm", "21:30"],
    ["930", "09:30"],
    ["1430", "14:30"],
    ["14:00", "14:00"],
    ["2", "14:00"],
    ["2:15", "14:15"],
    ["02:15", "02:15"],
    ["7", "07:00"],
    ["12", "12:00"],
    ["12 am", "00:00"],
    ["12 p.m.", "12:00"],
    ["noon", "12:00"],
    ["Midnight", "00:00"],
    ["0", "00:00"],
    ["24", null],
    ["9:75", null],
    ["13pm", null],
    ["soon", null],
    ["", null],
  ])("reads %j as %j", (words, time) => {
    expect(timeTyped(words)).toBe(time);
  });

  it.each([
    ["8", "19:00", "20:00"],
    ["9:30", "09:00", "09:30"],
    ["1", "11:30", "13:00"],
    ["1", "22:00", "01:00"],
    ["12", "23:00", "00:00"],
    ["8 am", "19:00", "08:00"],
    ["20:00", "19:00", "20:00"],
  ])("reads an end of %j after %j as %j, the first such time to come", (words, after, time) => {
    expect(timeTyped(words, after)).toBe(time);
  });

  it("says every time it keeps in words it can read back", () => {
    for (let at = 0; at < 1440; at += 15) expect(timeTyped(timeSaid(timeAt(at)))).toBe(timeAt(at));
  });

  it("goes round midnight, and says a length in hours and minutes", () => {
    expect(timeAt(1440 + 30)).toBe("00:30");
    expect([lengthSaid(30), lengthSaid(60), lengthSaid(90)]).toEqual([
      "30 min",
      "1 hr",
      "1 hr 30 min",
    ]);
  });
});
