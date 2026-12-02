// The time card in the sheet (FIX-SPEC-PILL P48): in the questions' place, a lead line and three or
// four times best first, each with a dot (filled when everyone is free, hollow with a conflict),
// the time in the user's zone, the other side's when it differs, and the reason in words. Choosing
// one shows Offer by email (quiet) and Book last as the main key; either answers the question, so
// the engine decides what acts (no path of the capsule's own). Without the field: words and chips.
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

describe("the time card's data (P48)", () => {
  it("keeps up to four well-formed options and drops a malformed set whole", () => {
    expect(timeOptionsOf({ time_options: options })).toHaveLength(3);
    expect(timeOptionsOf({ time_options: [{ label: "x" }] })).toBeNull();
    expect(timeOptionsOf({})).toBeNull();
  });
});

describe("the time card (P48)", () => {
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

  it("without the field the question is words and chips, as before", () => {
    openCapsule().view(view(undefined));
    expect(document.querySelector(".time-card")).toBeNull();
    expect(document.querySelector(".sheet-chips")).not.toBeNull();
  });
});

describe("the time card's foot is one row (REVIEW-FINAL section 6)", () => {
  it("puts the close key on the invitation's row before a time is chosen", () => {
    openCapsule().view(view(options));
    const close = screen.getByRole("button", { name: "Close" });
    const invite = document.querySelector("[data-invite]");
    expect(invite).not.toBeNull();
    expect(close.parentElement).toBe(invite?.parentElement);
  });
});
