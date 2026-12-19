// Per-message React ErrorBoundary isolation and raw content copy fallback.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MessageErrorBoundary } from "../../src/renderer/app/session/MessageErrorBoundary";

function CrashingMessage(): never {
  throw new Error("Malformed markdown AST");
}

describe("MessageErrorBoundary", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("isolates a render crash to that message while keeping sibling messages intact", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);

    render(
      <div>
        <MessageErrorBoundary rawContent="Healthy message before">
          <article>Healthy message before</article>
        </MessageErrorBoundary>
        <MessageErrorBoundary rawContent="Broken **markdown** payload">
          <CrashingMessage />
        </MessageErrorBoundary>
        <MessageErrorBoundary rawContent="Healthy message after">
          <article>Healthy message after</article>
        </MessageErrorBoundary>
      </div>,
    );

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Couldn't render this message");
    expect(screen.getByRole("button", { name: "Copy raw" })).toBeVisible();
    expect(screen.getByText("Healthy message before")).toBeVisible();
    expect(screen.getByText("Healthy message after")).toBeVisible();
  });

  it("copies raw message text to the clipboard and briefly shows Copied", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    const raw = '{"kind":"message","content":"Raw JSON fallback"}';
    render(
      <MessageErrorBoundary rawContent={raw}>
        <CrashingMessage />
      </MessageErrorBoundary>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Copy raw" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith(raw));
    expect(screen.getByRole("button", { name: "Copied" })).toBeVisible();
  });
});
