// The area's day (FIX-SPEC-AREAS 4.2, 6): Operations' `Today` holds the rest of the user's day, not
// declined, in order; none with the calendar off; a row in the page's right column says its time,
// who is on it in the Calendar's words, and `Brief ready` once the brief is a document, which it
// then opens.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Meeting } from "../../src/renderer/api/meetings";
import { boardShelves, TodaySide } from "../../src/renderer/app/work/board";
import { guestFaces, joinsNow, meetingsToday } from "../../src/renderer/app/work/board/meetings";
import { clockOf } from "../../src/renderer/lib/time";
import { createNavigator } from "../../src/renderer/store/nav";
import { draw, emptyReads, meeting, must, NOW } from "./board-fixtures";

describe("Operations' Today", () => {
  it("leaves out a declined meeting, one already over and tomorrow's, in order", () => {
    const tomorrow = meeting("tomorrow", 10);
    tomorrow.start = new Date(Date.parse(tomorrow.start) + 86_400_000).toISOString();
    tomorrow.end = new Date(Date.parse(tomorrow.end) + 86_400_000).toISOString();
    const late = meeting("late", 17);
    const soon = meeting("soon", new Date(NOW).getHours() + 1);
    const over = meeting("over", new Date(NOW).getHours() - 2);
    const declined = meeting("declined", 16, { declined: true });
    expect(meetingsToday([late, tomorrow, declined, over, soon], NOW).map((m) => m.id)).toEqual([
      "soon",
      "late",
    ]);
  });

  it("is not drawn with the calendar off", () => {
    expect(boardShelves(emptyReads("operations", { meetings: null })).today).toEqual([]);
  });
});

describe("a meeting in the area's day", () => {
  const today = (meetings: Meeting[]) => <TodaySide meetings={meetings} now={NOW} />;

  it("says Brief ready and opens the brief once it is a document", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    const ready = meeting("m1", 23, { brief: { state: "ready", documentId: "doc-brief" } });
    draw(today([ready]), { navigator });
    const row = screen.getByRole("button", { name: /Meeting m1$/ });
    expect(row).toHaveTextContent("Brief ready");
    await user.click(row);
    expect(navigator.$nav.get()).toMatchObject({ section: "documents", id: "doc-brief" });
  });

  it("opens the meeting while its brief is not ready", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    draw(today([meeting("m2", 23)]), { navigator });
    const row = screen.getByRole("button", { name: /Meeting m2$/ });
    expect(row).not.toHaveTextContent("Brief ready");
    await user.click(row);
    expect(navigator.$nav.get()).toMatchObject({ section: "meeting", id: "m2" });
  });

  it("prints its time as the Calendar does, with am or pm (E-5)", () => {
    const m = meeting("m3", 16);
    const { container } = draw(today([m]));
    expect(container.querySelector("[data-meeting-time]")).toHaveTextContent(
      clockOf(Date.parse(m.start)),
    );
    expect(clockOf(Date.parse(m.start))).toMatch(/ (am|pm)$/);
  });

  it("carries one Join key on the next meeting only while it is under way or within 15 minutes", () => {
    const soon = meeting("soon", 15, { joinUrl: "https://meet.example.com/abc" });
    soon.start = new Date(NOW + 10 * 60_000).toISOString();
    soon.end = new Date(NOW + 40 * 60_000).toISOString();
    const later = meeting("later", 22, { joinUrl: "https://meet.example.com/def" });
    expect(joinsNow(soon, NOW)).toBe(true);
    expect(joinsNow(later, NOW)).toBe(false);
    expect(joinsNow({ ...soon, joinUrl: null }, NOW)).toBe(false);
    const late = { ...soon, start: new Date(NOW + 20 * 60_000).toISOString() };
    expect(joinsNow(late, NOW)).toBe(false);
  });

  it("draws the Calendar's Join once, beside the row and not inside it", () => {
    const soon = meeting("soon", 15, { joinUrl: "https://meet.example.com/abc" });
    soon.start = new Date(NOW + 10 * 60_000).toISOString();
    soon.end = new Date(NOW + 40 * 60_000).toISOString();
    draw(today([soon, meeting("later", 22, { joinUrl: "https://meet.example.com/def" })]));
    const keys = screen.getAllByRole("button", { name: "Join" });
    expect(keys).toHaveLength(1);
    expect(screen.getByRole("button", { name: /Meeting soon$/ }).contains(must(keys[0]))).toBe(
      false,
    );
  });

  it("draws no Join on a meeting that is not joinable", () => {
    draw(today([meeting("m", 22)]));
    expect(screen.queryByRole("button", { name: "Join" })).toBeNull();
  });

  it("draws nothing with no meeting left today", () => {
    const { container } = draw(today([]));
    expect(container).toBeEmptyDOMElement();
  });

  it("names up to three guests who have a Rolodex page (V-R6)", () => {
    const people = ["Dana Ortiz", "Sam Lee", "Priya Shah", "Tom Okafor"].map(
      (name, i) =>
        ({
          id: `p${i}`,
          name,
          email: `${name.split(" ")[0]?.toLowerCase()}@acme.example`,
        }) as never,
    );
    const m = meeting("m5", 22, {
      attendees: ["Dana Ortiz", "Sam Lee", "stranger@globex.example", "Priya Shah", "Tom Okafor"],
    });
    const me = { name: "Jordan Avery", addresses: ["jordan@acme.example"] };
    expect(guestFaces(m, people, me)).toEqual(["Dana Ortiz", "Sam Lee", "Priya Shah"]);
    expect(
      guestFaces(meeting("m6", 22, { attendees: ["stranger@globex.example"] }), people, me),
    ).toEqual([]);
  });
});
