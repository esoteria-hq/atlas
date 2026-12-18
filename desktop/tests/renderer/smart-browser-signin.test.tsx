import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { QrSignInCard } from "../../src/renderer/app/session/QrSignInCard";
import { WebAuthnPickerCard } from "../../src/renderer/app/session/WebAuthnPickerCard";
import { createScreen } from "../../src/renderer/store/screen";
import { createSidePane } from "../../src/renderer/store/side-pane";
import type { EngineClient } from "../../src/shared/engine-client";

afterEach(() => {
  vi.useRealTimers();
});

describe("QrSignInCard", () => {
  it("renders inline SVG QR code and tappable HTTPS link for Google phone verification", () => {
    render(
      <QrSignInCard
        qr={{
          kind: "google_phone",
          url: "https://accounts.google.com/signin/v2/qr?challenge=9f3a",
          domain: "accounts.google.com",
          label: "Verify sign-in on your phone",
        }}
      />,
    );
    expect(screen.getByText("Verify sign-in on your phone")).toBeTruthy();
    expect(screen.getByText("Google verification")).toBeTruthy();
    expect(screen.getByRole("img", { name: "QR code for accounts.google.com" })).toBeTruthy();
    const link = screen.getByRole("link", { name: "Open sign-in link" }) as HTMLAnchorElement;
    expect(link.href).toBe("https://accounts.google.com/signin/v2/qr?challenge=9f3a");
  });
});

describe("WebAuthnPickerCard", () => {
  it("lets the user pick among multiple security-key accounts and submits screen.webauthn_select", async () => {
    const once = vi.fn().mockResolvedValue({
      status: "selected",
      credential_id: "cred-personal",
      message: "Selected security key account (cred-personal).",
    });
    const fakeEngine = { once } as unknown as EngineClient;

    render(
      <EngineContext.Provider value={fakeEngine}>
        <WebAuthnPickerCard
          sessionId="sess-1"
          challenge={{
            kind: "webauthn",
            challenge_id: "chal-multi",
            rp_id: "github.com",
            rp_name: "GitHub",
            timeout_ms: 5000,
            accounts: [
              {
                credential_id: "cred-work",
                rp_id: "github.com",
                user_name: "alex@company.com",
                display_name: "Work",
                authenticator_label: "YubiKey 5C",
              },
              {
                credential_id: "cred-personal",
                rp_id: "github.com",
                user_name: "alex@gmail.com",
                display_name: "Personal",
                authenticator_label: "YubiKey 5C",
              },
            ],
          }}
        />
      </EngineContext.Provider>,
    );

    fireEvent.click(screen.getByRole("radio", { name: /alex@gmail\.com/i }));
    fireEvent.click(screen.getByRole("button", { name: "Continue with selected passkey" }));

    await waitFor(() => {
      expect(once).toHaveBeenCalledWith("screen.webauthn_select", {
        session_id: "sess-1",
        challenge_id: "chal-multi",
        credential_id: "cred-personal",
        status: "selected",
      });
      expect(screen.getByText("Selected security key account (cred-personal).")).toBeTruthy();
    });
  });

  it("times out cleanly when no security key is plugged in", async () => {
    vi.useFakeTimers();
    const once = vi.fn().mockResolvedValue({
      status: "no_key_timeout",
      credential_id: null,
      message: "No security key detected. Try again or sign in another way.",
    });
    const fakeEngine = { once } as unknown as EngineClient;

    render(
      <EngineContext.Provider value={fakeEngine}>
        <WebAuthnPickerCard
          sessionId="sess-1"
          challenge={{
            kind: "webauthn",
            challenge_id: "chal-nokey",
            rp_id: "github.com",
            rp_name: "GitHub",
            timeout_ms: 2000,
            accounts: [],
          }}
        />
      </EngineContext.Provider>,
    );

    expect(screen.getByText("2s left")).toBeTruthy();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });

    expect(once).toHaveBeenCalledWith("screen.webauthn_select", {
      session_id: "sess-1",
      challenge_id: "chal-nokey",
      credential_id: null,
      status: "no_key_timeout",
    });
    expect(screen.getByText("No key detected")).toBeTruthy();
  });
});

describe("Screen active_tab_id hand-back sync", () => {
  it("forwards the active tab id when handing back control", async () => {
    const once = vi.fn().mockResolvedValue({
      holder: "atlas",
      task_id: null,
      continuation: "queued",
      active_tab_id: "tab-3",
    });
    const fakeEngine = {
      state: "closed",
      on: () => () => {},
      onState: () => () => {},
      onEvent: () => () => {},
      onProfileEvent: () => () => {},
      request: vi.fn().mockResolvedValue({ endings: [], computer: null }),
      once,
    } as unknown as EngineClient;
    const pane = createSidePane();
    const screenStore = createScreen(fakeEngine, pane);
    screenStore.follow("sess-tab");
    screenStore.setActiveTab("tab-3");

    await screenStore.handBack("done", { key: "call-1" });

    expect(once).toHaveBeenCalledWith("screen.hand_back", {
      session_id: "sess-tab",
      task_id: null,
      continue_session: true,
      ending: "done",
      ask: "call-1",
      active_tab_id: "tab-3",
    });
  });
});
