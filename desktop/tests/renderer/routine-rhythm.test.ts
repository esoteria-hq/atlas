// A routine's rhythm is drawn from its real schedule, and one that can't be read draws nothing.
import { expect, it } from "vitest";
import { cronRhythm, rhythmOf, saidRhythm } from "../../src/renderer/app/routines/rhythm";

it("reads the days and the hour of a weekly schedule, by number, name, list or range", () => {
  expect(cronRhythm("0 18 * * 0")).toEqual({ kind: "week", days: [0], at: [0.75] });
  expect(cronRhythm("0 6 * * MON-FRI")).toEqual({
    kind: "week",
    days: [1, 2, 3, 4, 5],
    at: [0.25],
  });
  expect(cronRhythm("0 12 * * 1,3,7")).toEqual({ kind: "week", days: [1, 3, 0], at: [0.5] });
});

it("reads a run every few hours as each of them", () => {
  expect(cronRhythm("0 */6 * * *")).toMatchObject({ at: [0, 0.25, 0.5, 0.75] });
  expect(cronRhythm("0 * * * *")).toMatchObject({ at: expect.objectContaining({ length: 24 }) });
});

it("reads the days of a month", () => {
  expect(cronRhythm("0 9 1,15 * *")).toEqual({ kind: "month", days: [1, 15] });
});

it("draws nothing for a schedule it can't read, or one no single picture says", () => {
  for (const cron of ["0 9 * 6 *", "0 9 1 * 1", "0 99 * * *", "often", "0 9 * *", "0 9 * * FOO"])
    expect(cronRhythm(cron), cron).toBeNull();
});

it("reads a built-in's own words, whose schedule comes no other way", () => {
  expect(saidRhythm("Every day at 6 am")).toMatchObject({
    days: [0, 1, 2, 3, 4, 5, 6],
    at: [0.25],
  });
  expect(saidRhythm("every weekday at 12 am")).toMatchObject({ days: [1, 2, 3, 4, 5], at: [0] });
  expect(saidRhythm("every Friday at 4:30 pm")).toMatchObject({ days: [5], at: [16.5 / 24] });
  expect(saidRhythm("every 10 min, 6 am to 10 pm")).toMatchObject({
    days: [0, 1, 2, 3, 4, 5, 6],
    at: expect.objectContaining({ 0: 0.25, length: 96 }),
  });
  expect(saidRhythm("after meetings")).toEqual({ kind: "meeting", side: "after" });
  expect(saidRhythm("When the transcript is ready")).toBeNull();
  expect(saidRhythm("Every morning")).toBeNull();
});

it("says a one-off's moment and an event's source", () => {
  expect(rhythmOf({ kind: "once", at: 1_760_000_000 })).toEqual({
    kind: "once",
    at: 1_760_000_000_000,
  });
  expect(rhythmOf({ kind: "event", source: "graph.mail" })).toEqual({
    kind: "event",
    source: "graph.mail",
  });
  expect(rhythmOf(null)).toBeNull();
});
