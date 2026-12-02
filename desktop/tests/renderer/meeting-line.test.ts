// The line Atlas says about a meeting once its call is over: written up, or why it wasn't.
import { expect, it } from "vitest";
import type { Meeting } from "../../src/renderer/api/meetings";
import { meetingLine } from "../../src/renderer/app/calendar/meeting-line";

const now = new Date(2026, 9, 10, 9).getTime();
/** A call with a buyer that ended an hour before now, its recording transcribed. */
const over: Meeting = {
  id: "buyer",
  title: "Buyer call",
  start: new Date(2026, 9, 10, 7, 30).toISOString(),
  end: new Date(2026, 9, 10, 8).toISOString(),
  attendees: ["priya@acme.com"],
  brief: { state: "absent" },
  transcript: { state: "ready" },
};

it("a call nobody spoke on says so, though the engine's note makes its write-up ready", () => {
  const silent: Meeting = { ...over, writeUp: { state: "ready" }, unwritten: "no_speech" };

  expect(meetingLine(silent, now, false)).toEqual({
    text: expect.stringMatching(/It was recorded, but nobody spoke\.$/) as string,
  });
  expect(meetingLine({ ...silent, transcriptOnly: true }, now, false)).toEqual({
    text: expect.stringMatching(/It was recorded, but nobody spoke\.$/) as string,
  });
});

it("a call someone spoke on is written up, or its transcript is ready", () => {
  expect(meetingLine({ ...over, writeUp: { state: "ready" } }, now, false).text).toMatch(
    /It's written up\.$/,
  );
  expect(meetingLine({ ...over, transcriptOnly: true }, now, false).text).toMatch(
    /The transcript is ready\.$/,
  );
});

it("a meeting days away says its brief comes before the call, not a day ahead the engine may not keep", () => {
  // The engine briefs a first meeting with someone outside the day before and any other an hour
  // before; the Calendar can't tell which this is, so it says what holds for both.
  const later: Meeting = {
    ...over,
    start: new Date(2026, 9, 13, 15).toISOString(),
    end: new Date(2026, 9, 13, 16).toISOString(),
    transcript: null,
  };
  expect(meetingLine(later, now, false).text).toMatch(/Atlas writes the brief before the call\.$/);
});
