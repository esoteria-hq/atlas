// Atlas's own small visual on an answer: a figure, a real table or one chart, first in the sheet.
import { act, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { ANSWER_WORD_MS, revealMs } from "../../src/shared/capsule-pace";
import { openCapsule } from "./capsule-harness";

const answer = (extra: Partial<Extract<CapsuleView, { kind: "answer" }>>): CapsuleView => ({
  kind: "answer",
  text: "Signups rose this week.",
  insertable: false,
  line: null,
  ...extra,
});

describe("the answer's visual", () => {
  it("draws a figure first, above the words", () => {
    openCapsule().view(
      answer({
        visual: {
          kind: "figure",
          label: "Signups this week",
          value: "1,204",
          change: { text: "12% on last week", direction: "up" },
        },
      }),
    );
    const visual = document.querySelector(".answer-visual");
    const words = screen.getByRole("article", { name: "Atlas's answer" });
    expect(
      (visual?.compareDocumentPosition(words) ?? 0) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(visual).toHaveTextContent("1,204");
    expect(visual).toHaveTextContent("12% on last week");
  });

  it("draws a real table, figures right-aligned", () => {
    openCapsule().view(
      answer({
        visual: { kind: "table", columns: ["Deal", "Value"], rows: [["Acme", "$48,000"]] },
      }),
    );
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("$48,000")).toHaveAttribute("data-number");
    expect(screen.getByText("Acme")).not.toHaveAttribute("data-number");
  });

  it("draws one chart as an image a screen reader can read", () => {
    openCapsule().view(
      answer({
        visual: {
          kind: "chart",
          form: "line",
          label: "Signups",
          unit: "/wk",
          points: [
            { label: "W1", value: 900 },
            { label: "W2", value: 1204 },
          ],
        },
      }),
    );
    expect(screen.getByRole("img", { name: "Signups: W1 900 to W2 1204" })).toBeInTheDocument();
  });

  it("never holds a frame or a picture from the web: a picture in the words stays a link", async () => {
    openCapsule().view(
      answer({
        text: "See ![chart](https://example.com/x.png)",
        visual: { kind: "figure", label: "Signups", value: "1" },
      }),
    );
    expect(await screen.findByRole("link", { name: "chart" })).toHaveAttribute(
      "href",
      "https://example.com/x.png",
    );
    expect(document.querySelector("iframe")).toBeNull();
    expect(document.querySelector("img")).toBeNull();
  });

  it("shows six rows of a long Markdown table and how many more", () => {
    vi.useFakeTimers();
    const rows = Array.from({ length: 12 }, (_, i) => `| r${i} | ${i} |`).join("\n");
    const text = `| A | B |\n|---|---|\n${rows}`;
    openCapsule().view(answer({ text }));
    act(() => vi.advanceTimersByTime(revealMs(text) + ANSWER_WORD_MS));
    expect(document.querySelectorAll(".sheet-md tbody tr")).toHaveLength(6);
    expect(screen.getByText("6 more rows")).toBeInTheDocument();
  });

  it("offers Open in Atlas for a bigger answer only when it can open", () => {
    const capsule = openCapsule();
    capsule.view(answer({ bigger: true }));
    expect(screen.queryByRole("button", { name: "Open in Atlas" })).toBeNull();
    capsule.view(answer({ bigger: true, openable: true }));
    expect(screen.getByRole("button", { name: "Open in Atlas" })).toBeInTheDocument();
  });
});
