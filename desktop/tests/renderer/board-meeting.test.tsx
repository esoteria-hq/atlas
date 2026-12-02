// Meeting tiles (FIX-SPEC-AREAS 4.2, 6): Operations' `Today` holds the rest of the user's day, not
// declined, in order; none with the calendar off; a tile says its time, who is on it in the
// Calendar's words, and `Brief ready` once the brief is a document, which it then opens.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import {
  guestFaces,
  joinsNow,
  meetingsToday,
  MeetingTile,
} from "../../src/renderer/app/work/board/MeetingTile";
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

describe("a meeting tile", () => {
  it("says Brief ready and opens the brief once it is a document", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    const ready = meeting("m1", 23, { brief: { state: "ready", documentId: "doc-brief" } });
    const reads = emptyReads("operations", { meetings: [ready] });
    draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
      { navigator },
    );
    const tile = screen.getByRole("button", { name: /Meeting m1$/ });
    expect(tile).toHaveTextContent("Brief ready");
    expect(tile).toHaveTextContent("Dana Ortiz, Sam Lee");
    await user.click(tile);
    expect(navigator.$nav.get()).toMatchObject({ section: "documents", id: "doc-brief" });
  });

  it("opens the meeting while its brief is not ready", async () => {
    const user = userEvent.setup();
    let opened = 0;
    draw(<MeetingTile meeting={meeting("m2", 23)} who={null} onOpen={() => (opened += 1)} />);
    const tile = screen.getByRole("button");
    expect(tile).not.toHaveTextContent("Brief ready");
    await user.click(tile);
    expect(opened).toBe(1);
  });

  it("draws its time as its figure at 17 px medium, fixed, marked as the tile's visual (V-R26b)", () => {
    const { container } = draw(
      <MeetingTile meeting={meeting("m4", 16)} who={null} onOpen={() => {}} />,
    );
    const time = must(container.querySelector("[data-meeting-time]"));
    expect(time).toHaveAttribute("data-tile-visual");
    expect(time).toHaveClass("text-title", "font-medium");
    expect(time.className).not.toMatch(/text-page|text-display/);
  });

  it("keeps its head row a small face tall with no faces, so its time sits level with its neighbours' (9.3 H12)", () => {
    const { container } = draw(
      <MeetingTile meeting={meeting("m5", 16)} who={null} onOpen={() => {}} />,
    );
    const head = must(container.querySelector("[data-meeting-time]")?.parentElement);
    expect(head).toHaveClass("min-h-7");
  });

  it("prints its time as the Calendar does, with am or pm (E-5)", () => {
    const m = meeting("m3", 16);
    draw(<MeetingTile meeting={m} who={null} onOpen={() => {}} />);
    expect(screen.getByRole("button")).toHaveTextContent(clockOf(Date.parse(m.start)));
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

  it("draws the Calendar's Join once, beside the tile and not inside it", () => {
    const soon = meeting("soon", 15, { joinUrl: "https://meet.example.com/abc" });
    const { container } = draw(
      <MeetingTile meeting={soon} who={null} onOpen={() => {}} joinable now={NOW} />,
    );
    const keys = screen.getAllByRole("button", { name: "Join" });
    expect(keys).toHaveLength(1);
    expect(must(container.querySelector("[data-tile-id]")).querySelector("[data-join]")).toBeNull();
  });

  it("draws no Join on a meeting that is not joinable", () => {
    draw(<MeetingTile meeting={meeting("m", 22)} who={null} onOpen={() => {}} />);
    expect(screen.queryByRole("button", { name: "Join" })).toBeNull();
  });

  it("wraps its title to two lines before it is cut, with who is on it at the foot", () => {
    const long = meeting("offsite", 22, {
      title: "Offsite planning with the Contoso and Fabrikam account teams",
      attendees: ["Dana Ortiz"],
    });
    const { container } = draw(
      <MeetingTile meeting={long} who="Dana Ortiz and 3 others" onOpen={() => {}} />,
    );
    const name = must(container.querySelector("[data-face-name]"));
    expect(name).toHaveClass("line-clamp-2");
    expect(name).not.toHaveClass("truncate");
    expect(container.querySelector("[data-face-line]")).toBeNull();
    expect(screen.getByRole("button")).toHaveTextContent("Dana Ortiz and 3 others");
  });

  it("sets who is on it in a span of its own that truncates, so a cut list ends in the ellipsis (9.3 H13)", () => {
    const { container } = draw(
      <MeetingTile
        meeting={meeting("m6", 18)}
        who="Sam Lee, Priya Shah, Tom Okafor"
        onOpen={() => {}}
      />,
    );
    const names = [...container.querySelectorAll("span")].find(
      (el) => el.childElementCount === 0 && el.textContent === "Sam Lee, Priya Shah, Tom Okafor",
    );
    expect(names).toHaveClass("truncate");
    // Its own span inside the foot's flex box: a flex box clips its text without the ellipsis.
    expect(names).not.toHaveClass("flex");
    expect(names?.parentElement).toHaveClass("flex");
  });

  it("leads its foot with the faces of guests who have a Rolodex page, three at most (V-R6)", () => {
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
    const names = guestFaces(m, people, me);
    expect(names).toEqual(["Dana Ortiz", "Sam Lee", "Priya Shah"]);
    const { container } = draw(
      <MeetingTile meeting={m} who="Dana Ortiz and 4 others" faces={names} onOpen={() => {}} />,
    );
    const faces = [...container.querySelectorAll("[data-meeting-faces] [data-face]")].map(
      (f) => f.textContent,
    );
    expect(faces).toEqual(["DO", "SL", "PS"]);
    // Whole and side by side, never overlapped (M-14): 28 px, 4 px apart, no ring.
    expect(container.querySelector("[data-meeting-faces]")).toHaveClass("gap-1");
    for (const face of container.querySelectorAll("[data-meeting-faces] [data-face]")) {
      expect(face).toHaveClass("size-7", "text-label");
      expect(face.getAttribute("class") ?? "").not.toMatch(/-ml-|ring-/);
    }
    expect(
      guestFaces(meeting("m6", 22, { attendees: ["stranger@globex.example"] }), people, me),
    ).toEqual([]);
  });
});
