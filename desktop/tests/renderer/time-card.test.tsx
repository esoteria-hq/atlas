// The time card in the sheet.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { timeOptionsOf } from "../../src/shared/time-options";
import { openCapsule } from "./capsule-harness";

const options = [
  {
    label: "Thursday 3pm",
    start: "2026-11-19T15:00:00",
    end: "2026-11-19T15:30:00",
    free: true,
    reason: "Everyone is free.",
    theirs: "8pm in London",
  },
  {
    label: "Friday 10am",
    start: "2026-11-20T10:00:00",
    end: "2026-11-20T10:30:00",
    free: false,
    reason: "Priya has a call until 10:15.",
  },
  {
    label: "Monday 2pm",
    start: "2026-11-23T14:00:00",
    end: "2026-11-23T14:30:00",
    free: true,
    reason: "Everyone is free.",
  },
];
const view = (times: unknown): CapsuleView => ({
  kind: "questions",
  lead: "Which date works for the Acme call?",
  questions: [
    {
      question: "Which date works for the Acme call?",
      options: ["Thursday 3pm", "Friday 10am", "Monday 2pm"],
      answer_kind: "choice",
      time_options: times,
    } as never,
  ],
  line: null,
});

describe("the time card's data", () => {
  it("keeps up to four well-formed options and drops a malformed set whole", () => {
    expect(timeOptionsOf({ time_options: options })).toHaveLength(3);
    expect(timeOptionsOf({ time_options: [{ label: "x" }] })).toBeNull();
    expect(timeOptionsOf({})).toBeNull();
  });
});

describe("the time card", () => {
  it("draws the rows best first, each dot saying its state in words too", () => {
    openCapsule().view(view(options));
    const rows = document.querySelectorAll(".time-card-row");
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveAttribute("data-free");
    expect(rows[1]).not.toHaveAttribute("data-free");
    expect(rows[1]).toHaveTextContent("Priya has a call until 10:15.");
    expect(rows[0]).toHaveTextContent("8pm in London");
    expect(document.querySelector(".sheet-chips")).toBeNull();
  });

  it("draws a time on the user's own clock, whatever this computer's says", () => {
    const [first] = options;
    const at = { ...first, start: "2026-11-19T20:00:00Z", end: "2026-11-19T20:30:00Z" };
    openCapsule().view({ ...view([at]), zone: "America/New_York" } as CapsuleView);
    expect(document.querySelector(".time-card-when")).toHaveTextContent("Thu 3 pm");
    openCapsule().view({ ...view([at]), zone: "Asia/Tokyo" } as CapsuleView);
    expect([...document.querySelectorAll(".time-card-when")].at(-1)).toHaveTextContent("Fri 5 am");
  });

  it("choosing a time shows Offer by email, then Book last as the main key; Book answers", async () => {
    const capsule = openCapsule();
    capsule.view(view(options));
    expect(screen.queryByRole("button", { name: "Book" })).toBeNull();
    await capsule.user.click(screen.getByRole("radio", { name: /Friday/ }));
    const keys = [...document.querySelectorAll(".sheet-keys button")].map((k) => k.textContent);
    expect(keys.slice(-2)).toEqual(["Offer by email", "Book"]);
    expect(screen.getByRole("button", { name: "Book" })).toHaveAttribute("data-main-key");
    await capsule.user.click(screen.getByRole("button", { name: "Book" }));
    expect(capsule.pressed()).toEqual([{ kind: "answers", answers: ["Book Friday 10am"] }]);
  });
});

describe("the time card's foot is one row", () => {});
