// Point and Chat capsule UI: Point button on the listening capsule, and the prompt sheet above it.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { openCapsule } from "./capsule-harness";

const THUMB = "data:image/jpeg;base64,/9j/2wBDAA==";

describe("capsule Point and Chat", () => {
  it("shows the Point button on a Compose listening capsule and triggers point-start", async () => {
    const { view, pressed, user } = openCapsule();
    view({ kind: "listening", canPoint: true });

    const button = screen.getByRole("button", { name: "Point at screen" });
    expect(button).toHaveTextContent("Point");

    await user.click(button);
    expect(pressed()).toEqual([{ kind: "point-start" }]);
  });

  it("hides the Point button when listening cannot point (Dictate or bead)", () => {
    const { view } = openCapsule();
    view({ kind: "listening" });
    expect(screen.queryByRole("button", { name: "Point at screen" })).toBeNull();

    view({ kind: "listening", bead: true, canPoint: true });
    expect(screen.queryByRole("button", { name: "Point at screen" })).toBeNull();
  });

  it("renders the picked screen target above the capsule and submits typed prompts", async () => {
    const { view, pressed, user } = openCapsule();
    view({
      kind: "point-ask",
      label: "Google Chrome · 420 × 260",
      thumbnail: THUMB,
      width: 420,
      height: 260,
    });

    expect(screen.getByText("Google Chrome · 420 × 260")).toBeInTheDocument();
    expect(screen.getByText("Point and Chat")).toBeInTheDocument();
    const ask = screen.getByRole("button", { name: "Ask" });
    expect(ask).toBeDisabled();

    const input = screen.getByRole("textbox", { name: "Ask Atlas about this selection" });
    await user.type(input, "What is the total here?{Enter}");

    expect(pressed()).toEqual([{ kind: "point-submit", text: "What is the total here?" }]);

    await user.click(screen.getByRole("button", { name: "Pick again" }));
    expect(pressed().at(-1)).toEqual({ kind: "point-repick" });
  });
});
