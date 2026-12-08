// P2-D2: Linux and Windows keyboard shortcut parity (Ctrl+, Ctrl+1..9, Ctrl+[/], Ctrl+Shift+S,
// Ctrl+Z outside inputs, and Ctrl+Enter on cards) without adding a Linux menu bar.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { pressMainKey } from "../../src/renderer/components/card-frame";
import { clearUndo, pushUndo } from "../../src/renderer/store/undo";
import { FakeSettings } from "./fake-settings";
import { openMainWindow } from "./open-main-window";

afterEach(() => clearUndo());

describe("Linux and Windows keyboard shortcuts parity", () => {
  it("handles Ctrl+, Settings, Ctrl+2 Needs you, Ctrl+[ Back, Ctrl+] Forward, Ctrl+Shift+S fold, and Ctrl+Z undo on Linux", async () => {
    await openMainWindow({ platform: "linux", sources: new FakeSettings().sources });

    // Ctrl+, opens Settings.
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    expect(await screen.findByRole("navigation", { name: "Settings" })).toBeInTheDocument();

    // Ctrl+[ goes back from Settings.
    fireEvent.keyDown(window, { key: "[", ctrlKey: true });
    await waitFor(() => expect(screen.queryByRole("navigation", { name: "Settings" })).toBeNull());

    // Ctrl+] goes forward back to Settings.
    fireEvent.keyDown(window, { key: "]", ctrlKey: true });
    expect(await screen.findByRole("navigation", { name: "Settings" })).toBeInTheDocument();

    // Ctrl+2 navigates to Needs you.
    fireEvent.keyDown(window, { key: "2", ctrlKey: true });
    expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeInTheDocument();

    // Ctrl+Shift+S toggles sidebar collapse/expand.
    expect(screen.getByRole("button", { name: "Collapse sidebar" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "S", ctrlKey: true, shiftKey: true });
    expect(await screen.findByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "S", ctrlKey: true, shiftKey: true });
    expect(await screen.findByRole("button", { name: "Collapse sidebar" })).toBeInTheDocument();

    // Ctrl+Z runs app Undo when focus is not in an editable field.
    const undone = vi.fn();
    pushUndo({ label: "Test undo", undo: undone, until: Date.now() + 10_000 });
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await waitFor(() => expect(undone).toHaveBeenCalledTimes(1));
  });

  it("activates a card's main key on Ctrl+Enter as well as Cmd+Enter", () => {
    const clicked = vi.fn();
    const container = document.createElement("div");
    const button = document.createElement("button");
    button.setAttribute("data-main-key", "");
    button.addEventListener("click", clicked);
    container.appendChild(button);

    pressMainKey(
      {
        repeat: false,
        key: "Enter",
        ctrlKey: true,
        metaKey: false,
        altKey: false,
        shiftKey: false,
        currentTarget: container,
        preventDefault: vi.fn(),
      } as unknown as React.KeyboardEvent<HTMLElement>,
      true,
    );
    expect(clicked).toHaveBeenCalledTimes(1);
  });
});
