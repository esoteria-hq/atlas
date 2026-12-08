// Settings › Voice and keys: Speech to text group (Windows fallback and Deepgram key management).
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, settingsTo } from "./open-main-window";

describe("Speech to text settings", () => {
  it("shows Windows fallback guidance and saves and removes a Deepgram API key", async () => {
    const engine = new FakeEngine();
    engine.speech.view = {
      active_id: "parakeet-tdt-0.6b-v3",
      active_name: "Parakeet v3",
      local_supported: false,
      deepgram_source: null,
      openai_available: false,
    };

    const page = await openMainWindow({ engine, platform: "win32" });
    await settingsTo(page.user, "Voice and keys");

    expect(await screen.findByText("Needs a key")).toBeInTheDocument();
    expect(screen.getByText(/Local speech is unavailable on this computer/i)).toBeInTheDocument();

    const input = screen.getByLabelText("Deepgram API key");
    await page.user.type(input, "dg-secret-key-123");
    await page.user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(screen.getByText("Deepgram Nova-3")).toBeInTheDocument());
    expect(engine.speech.savedKeys).toEqual(["dg-secret-key-123"]);

    await page.user.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(screen.getByText("Needs a key")).toBeInTheDocument());
  });
});
