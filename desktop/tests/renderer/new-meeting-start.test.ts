// Where the New meeting form's start opens.
import { expect, it } from "vitest";
import { firstStart } from "../../src/renderer/app/calendar/NewMeetingForm";

const at = (day: number, hour: number, minute = 0) => new Date(2026, 9, day, hour, minute);

it("opens at 9:00 on a day still to come, and on today before 9:00", () => {
  expect(firstStart(at(21, 0), at(20, 14, 10))).toEqual(at(21, 9));
  expect(firstStart(at(20, 0), at(20, 8, 15))).toEqual(at(20, 9));
});

it("opens today at the next half hour once 9:00 has passed", () => {
  expect(firstStart(at(20, 0), at(20, 14, 10))).toEqual(at(20, 14, 30));
  expect(firstStart(at(20, 0), at(20, 14, 40))).toEqual(at(20, 15));
  expect(firstStart(at(20, 0), at(20, 23, 45))).toEqual(at(21, 0));
});
