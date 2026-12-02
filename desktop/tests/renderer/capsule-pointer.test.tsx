// The capsule tells main when a mouse button goes down and up on what it draws, so main can give
// the front back to the app the user was in (main/capsule-front.ts).
import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { openCapsule, answer, article } from "./capsule-harness";

const pointerReports = (sent: { kind: string }[]) =>
  sent.filter((action) => action.kind === "pointer-down" || action.kind === "pointer-up");

describe("a press on the capsule", () => {
  it("tells main of a button down and up on the sheet, its × included", () => {
    const capsule = openCapsule();
    capsule.view(answer("Thursday works."));

    const close = screen.getByRole("button", { name: "Close" });
    fireEvent.pointerDown(close);
    fireEvent.pointerUp(close);
    const words = article();
    fireEvent.pointerDown(words);
    fireEvent.pointerUp(document.body);

    expect(pointerReports(capsule.sent())).toEqual([
      { kind: "pointer-down" },
      { kind: "pointer-up" },
      { kind: "pointer-down" },
      { kind: "pointer-up" },
    ]);
  });

  it("tells main of a button down and up on the bar", () => {
    const capsule = openCapsule();
    capsule.view({
      kind: "notice",
      text: "Microphone is off",
      act: { label: "Open Settings", does: "mic-settings" },
    });

    const key = screen.getByRole("button", { name: "Open Settings" });
    fireEvent.pointerDown(key);
    fireEvent.pointerUp(key);

    expect(pointerReports(capsule.sent())).toEqual([
      { kind: "pointer-down" },
      { kind: "pointer-up" },
    ]);
  });

  it("says nothing of the glass around them", () => {
    const capsule = openCapsule();
    capsule.view(answer("Thursday works."));

    const glass = document.querySelector(".capsule-stack");
    if (!glass) throw new Error("no capsule stack");
    fireEvent.pointerDown(glass);
    fireEvent.pointerUp(glass);
    fireEvent.pointerUp(article());

    expect(pointerReports(capsule.sent())).toEqual([]);
  });
});
