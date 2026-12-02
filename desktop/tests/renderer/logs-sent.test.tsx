// Help, Send logs to Esoteria: the main window says how the send went, as main tells it.
import { act, cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { openMainWindow } from "./open-main-window";

describe("sending the desktop's logs", () => {
  afterEach(cleanup);

  it("shows main's sentence for how it went", async () => {
    const listeners = new Set<(said: string) => void>();
    await openMainWindow({
      bridge: {
        logs: {
          onSent: (listener) => {
            listeners.add(listener);
            return () => listeners.delete(listener);
          },
        },
      },
    });

    act(() => {
      for (const listener of listeners) listener("Logs sent to Esoteria.");
    });

    expect(await screen.findByText("Logs sent to Esoteria.")).toBeTruthy();
  });

  it("stops listening once the window is gone", async () => {
    const listeners = new Set<(said: string) => void>();
    await openMainWindow({
      bridge: {
        logs: {
          onSent: (listener) => {
            listeners.add(listener);
            return () => listeners.delete(listener);
          },
        },
      },
    });
    expect(listeners.size).toBe(1);

    cleanup();

    expect(listeners.size).toBe(0);
  });
});
