// Renderer tests for the floating PermissionCoach pill and guided Onboarding setup button.
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { CoachAction, CoachView } from "../../src/preload/permission-coach";
import { PermissionCoach } from "../../src/renderer/app/permission-coach/PermissionCoach";
import { FakeComputer } from "./fake-grants";
import { openMainWindow } from "./open-main-window";

const SAMPLE_VIEW: CoachView = {
  visible: true,
  steps: [
    {
      key: "accessibility",
      title: "Accessibility",
      why: "Writes drafts where you type and reads your active window",
      reopens: false,
    },
    {
      key: "input_monitoring",
      title: "Input Monitoring",
      why: "Listens for fn in any app",
      reopens: false,
    },
    {
      key: "screen_recording",
      title: "Screen Recording",
      why: "Sees your active window when you talk to Atlas",
      reopens: false,
    },
  ],
  index: 0,
  granted: [],
  justGranted: null,
  completed: false,
  appName: "Atlas",
  canDrag: true,
};

describe("PermissionCoach floating pill", () => {
  it("renders draggable Atlas chip, starts native OS drag on dragstart, and handles Skip/Close", async () => {
    let emit: ((view: CoachView) => void) | null = null;
    const actions: CoachAction[] = [];
    const startDrag = vi.fn();
    (window as unknown as { atlas: Record<string, unknown> }).atlas = {
      ...window.atlas,
      permissionCoach: {
        onView: (listener: (view: CoachView) => void) => {
          emit = listener;
          return () => {
            emit = null;
          };
        },
        act: (action: CoachAction) => {
          actions.push(action);
        },
        startDrag,
      },
    };

    const user = userEvent.setup();
    render(<PermissionCoach />);
    act(() => emit?.(SAMPLE_VIEW));

    expect(screen.getByText("Drag Atlas into the list above")).toBeVisible();
    expect(
      screen.getByText("Writes drafts where you type and reads your active window"),
    ).toBeVisible();
    const chip = screen.getByRole("button", { name: "Drag Atlas into System Settings" });
    expect(chip).toHaveAttribute("draggable", "true");

    fireEvent.dragStart(chip);
    expect(startDrag).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Skip" }));
    expect(actions).toContainEqual({ kind: "next" });

    await user.click(screen.getByRole("button", { name: "Close permission guide" }));
    expect(actions).toContainEqual({ kind: "dismiss" });
  });

  it("offers one-click guided setup on Onboarding that asks Microphone then launches the drag coach", async () => {
    const computer = new FakeComputer({ onboarded: false });
    computer.answers.accessibility = "prompt";
    computer.answers.input_monitoring = "prompt";
    computer.answers.screen_recording = "prompt";
    const { user } = await openMainWindow({ computer });

    expect(
      await screen.findByRole("heading", { level: 1, name: "Let Atlas in on this Mac." }),
    ).toBeVisible();
    const setupAll = screen.getByRole("button", { name: "Set up all permissions" });
    await user.click(setupAll);

    await waitFor(() => expect(computer.asked).toEqual(["mic"]));
    expect(computer.guided).toEqual([["accessibility", "input_monitoring", "screen_recording"]]);
  });
});
