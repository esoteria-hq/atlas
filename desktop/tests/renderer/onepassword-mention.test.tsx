// Integration and unit tests for the merge-safe @1Password composer mention helper across
// AskBox (Home) and Composer (Session), including inline Connect when detected & disconnected.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { OnePasswordConnectMode } from "../../src/contract/generated";
import type { OnePasswordStatusView } from "../../src/renderer/api/onepassword";
import type { OnePasswordDeviceDetection } from "../../src/shared/onepassword";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, reachAtlas } from "./open-main-window";
import { openSessionPage } from "./open-session";

function setupMentionEngine(
  engine: FakeEngine,
  initial: Partial<OnePasswordStatusView> = {},
): { calls: { method: string; params: unknown }[]; status: OnePasswordStatusView } {
  const state: { calls: { method: string; params: unknown }[]; status: OnePasswordStatusView } = {
    calls: [],
    status: {
      connected: false,
      mode: "disconnected",
      account_label: null,
      app_version: "8.12.0",
      auto_fill: false,
      active_leases: 0,
      detected_on_device: false,
      detected_platform: null,
      pairing_error: null,
      ...initial,
    },
  };

  Reflect.set(
    engine.handlers,
    "onepassword.status",
    (_params: unknown, { answer }: { answer: (res: unknown) => void }) => {
      answer(structuredClone(state.status));
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.device_detected",
    (
      params: { detected: boolean; platform: string | null; app_version?: string | null },
      { answer }: { answer: (res: unknown) => void },
    ) => {
      state.status = {
        ...state.status,
        detected_on_device: params.detected,
        detected_platform: params.platform,
        app_version: params.app_version ?? state.status.app_version ?? null,
      };
      answer(structuredClone(state.status));
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.connect",
    (params: { mode: OnePasswordConnectMode }, { answer }: { answer: (res: unknown) => void }) => {
      state.calls.push({ method: "onepassword.connect", params });
      state.status = {
        ...state.status,
        connected: true,
        mode: params.mode,
        account_label: "Work",
      };
      answer(structuredClone(state.status));
    },
  );
  return state;
}

const DETECTED_LINUX: OnePasswordDeviceDetection = {
  detected: true,
  platform: "linux",
  app_version: "8.12.0",
  cli_available: true,
  app_path: "/opt/1Password/1password",
  cli_path: "/usr/bin/op",
};

describe("@1Password mention helper", () => {
  it("shows @1Password suggestion on @, @1, @1p, @1password in Session Composer when connected and inserts at caret", async () => {
    const engine = new FakeEngine();
    setupMentionEngine(engine, { connected: true, mode: "brokered_oauth" });
    const { user, messageBox } = await openSessionPage(engine);

    const box = messageBox();
    await user.type(box, "Sign in with @");
    const strip = await screen.findByRole("region", { name: "@1Password suggestion" });
    expect(
      within(strip).getByText("Use your 1Password logins without a shared vault"),
    ).toBeVisible();
    expect(within(strip).queryByRole("button", { name: "Connect" })).toBeNull();

    await user.type(box, "1p");
    await user.click(within(strip).getByRole("button", { name: /@1Password/ }));

    expect(box).toHaveValue("Sign in with @1Password ");
    expect(screen.queryByRole("region", { name: "@1Password suggestion" })).toBeNull();
  });

  it("shows inline Connect in Home AskBox when detected locally & disconnected, connects cleanly, and hides inside emails", async () => {
    const engine = new FakeEngine();
    const fake = setupMentionEngine(engine, {
      connected: false,
      detected_on_device: true,
      detected_platform: "linux",
    });

    const { user } = await openMainWindow({
      engine,
      bridge: { onepassword: { detect: async () => DETECTED_LINUX } },
    });

    reachAtlas();
    const askBox = await screen.findByRole("textbox", { name: "Ask Atlas" });
    await user.type(askBox, "alice@1p");
    expect(screen.queryByRole("region", { name: "@1Password suggestion" })).toBeNull();

    await user.clear(askBox);
    await user.type(askBox, "Open Linear using @1pa");

    const strip = await screen.findByRole("region", { name: "@1Password suggestion" });
    const connectButton = within(strip).getByRole("button", { name: "Connect" });
    await user.click(connectButton);

    await waitFor(() =>
      expect(fake.calls.some((call) => call.method === "onepassword.connect")).toBe(true),
    );
    await waitFor(() =>
      expect(within(strip).queryByRole("button", { name: "Connect" })).toBeNull(),
    );

    await user.click(within(strip).getByRole("button", { name: /@1Password/ }));
    expect(askBox).toHaveValue("Open Linear using @1Password ");
  });

  it("does not suggest @1Password when neither connected nor locally detected", async () => {
    const engine = new FakeEngine();
    setupMentionEngine(engine, { connected: false, detected_on_device: false });
    const { user, messageBox } = await openSessionPage(engine);

    await user.type(messageBox(), "Check @1p");
    expect(screen.queryByRole("region", { name: "@1Password suggestion" })).toBeNull();
  });
});
