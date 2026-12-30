// The website's voice keys (window.atlas.voice).
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { HeardOutcome, VoiceBridge } from "../../src/preload/bridge";
import type { FakeCompose } from "./fake-bridge";
import { openMainWindow, railTo, statuses, reachAtlas } from "./open-main-window";

function voiceHearing(words: string, compose: () => FakeCompose): VoiceBridge {
  return {
    dictate: async () => ({ stop: async () => words, cancel: () => undefined }),
    compose: async () => ({
      stop: async (): Promise<HeardOutcome> =>
        (await compose().say(words)) ?? { kind: "unhandled" },
      cancel: () => undefined,
    }),
  };
}

describe("voice at the website", () => {
  it("the mic in the ask box types what the rep said into it", async () => {
    let compose: FakeCompose | null = null;
    const page = await openMainWindow({
      platform: "web",
      bridge: { voice: voiceHearing("Draft a note to Acme", () => compose as FakeCompose) },
    });
    compose = page.compose;

    reachAtlas();
    await page.user.click(screen.getByRole("button", { name: "Talk" }));
    await page.user.click(await screen.findByRole("button", { name: "Stop and type it in" }));

    await waitFor(() =>
      expect(screen.getByRole("textbox", { name: "Ask Atlas" })).toHaveValue(
        "Draft a note to Acme",
      ),
    );
  });

  it("Talk to Atlas, held, works the page and says what the words did", async () => {
    let compose: FakeCompose | null = null;
    const page = await openMainWindow({
      platform: "web",
      bridge: { voice: voiceHearing("approve", () => compose as FakeCompose) },
    });
    compose = page.compose;
    await railTo(page.user, "Settings");

    const talk = screen.getByRole("button", { name: "Talk to Atlas" });
    await act(async () => {
      fireEvent.pointerDown(talk, { pointerId: 1 });
    });
    await act(async () => {
      fireEvent.pointerUp(talk, { pointerId: 1 });
    });

    await waitFor(() => expect(statuses()).toContain("No card here for Atlas to act on."));
  });

  it("the desktop omits the web-only Talk to Atlas key while offering inline mic dictation", async () => {
    await openMainWindow();
    reachAtlas();

    expect(screen.queryByRole("button", { name: "Talk to Atlas" })).toBeNull();
    expect(screen.getByRole("button", { name: "Talk" })).toBeInTheDocument();
  });
});
