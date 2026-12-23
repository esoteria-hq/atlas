// Point and Chat capsule UI: Point button on initial listening capsule, Option B docked thumbnail
// voice pill, compact working thumbnail, pointed answer context chip, and fallback point-ask sheet.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { openCapsule } from "./capsule-harness";

const THUMB = "data:image/jpeg;base64,/9j/2wBDAA==";
const POINTED = {
  label: "Stripe · 390 × 46",
  sizeLabel: "390 × 46",
  thumbnail: THUMB,
  width: 390,
  height: 46,
};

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

  it("docks the pointed thumbnail inside the listening pill with the Compose keycap and triggers point-repick on click", async () => {
    const { view, pressed, user } = openCapsule();
    view({ kind: "listening", pointed: POINTED });

    const dock = screen.getByRole("button", { name: /Picked Stripe · 390 × 46/i });
    expect(dock).toHaveTextContent("390 × 46");
    expect(dock.querySelector("img")).toHaveAttribute("src", THUMB);
    // Voice-only Option B pill: no Point button, no typing input, no Send button.
    expect(screen.queryByRole("button", { name: "Point at screen" })).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("button", { name: "Ask" })).toBeNull();
    expect(document.querySelector(".capsule-point-caps")).toHaveTextContent("⌥Space");

    await user.click(dock);
    expect(pressed()).toEqual([{ kind: "point-repick" }]);
  });

  it("keeps the compact pointed thumbnail inside the working pill beside heard words", () => {
    const { view } = openCapsule();
    view({
      kind: "working",
      going: true,
      line: null,
      heard: "What is the due date?",
      pointed: POINTED,
    });

    const thumb = document.querySelector<HTMLImageElement>(".capsule-point-working img");
    expect(thumb).not.toBeNull();
    expect(thumb).toHaveAttribute("src", THUMB);
    expect(screen.getByText("What is the due date?")).toBeInTheDocument();
  });

  it("shows the pointed region chip above the answer text in the answer sheet", () => {
    const { view } = openCapsule();
    view({
      kind: "answer",
      text: "Invoice #4021 is due Friday.",
      insertable: false,
      line: null,
      pointed: POINTED,
    });

    expect(screen.getByText("Stripe · 390 × 46")).toBeInTheDocument();
    const thumb = document.querySelector<HTMLImageElement>(".sheet-point-context img");
    expect(thumb).toHaveAttribute("src", THUMB);
  });

  it("renders the fallback point-ask sheet with optional notice line and submits typed prompts", async () => {
    const { view, pressed, user } = openCapsule();
    view({
      kind: "point-ask",
      label: "Google Chrome · 420 × 260",
      thumbnail: THUMB,
      width: 420,
      height: 260,
      line: "Atlas needs the microphone.",
    });

    expect(screen.getByText("Google Chrome · 420 × 260")).toBeInTheDocument();
    expect(screen.getByText("Atlas needs the microphone.")).toBeInTheDocument();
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

it("switches Ask Atlas to a plain, focused prompt, scoped to one listening press", async () => {
  const { view, user, pressed } = openCapsule();
  view({ kind: "listening", canPoint: true, typeId: "first" });
  await user.click(screen.getByRole("button", { name: "Type" }));
  expect(pressed()).toContainEqual({ kind: "type-start", id: "first" });
  view({ kind: "point-ask", typeId: "first" });
  expect(screen.queryByText("Pick again")).toBeNull();
  expect(screen.getByRole("textbox", { name: "Ask Atlas" })).toHaveFocus();
  await user.keyboard("Explain this{Enter}");
  expect(pressed()).toContainEqual({ kind: "point-submit", text: "Explain this", id: "first" });
  view({ kind: "point-ask", typeId: "second" });
  expect(screen.getByRole("textbox")).toHaveValue("");
  await user.click(screen.getByRole("button", { name: "Close" }));
  expect(pressed()).toContainEqual({ kind: "type-cancel", id: "second" });
});
