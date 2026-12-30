// Integration tests for 1Password in Settings › Connectors (tile, Connect, Ask before each
// login toggle, active lease count, clean ConfirmDisconnect, pairing error recovery) and the
// compact 1Password zero-shared-vault status strip in Settings › Vault.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { OnePasswordConnectMode } from "../../src/contract/generated";
import type { OnePasswordStatusView } from "../../src/renderer/api/onepassword";
import type { OnePasswordDeviceDetection } from "../../src/shared/onepassword";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

interface OnePasswordBackendState {
  status: OnePasswordStatusView;
  calls: { method: string; params: unknown }[];
  pushStatus: (next?: Partial<OnePasswordStatusView>) => void;
}

function setupOnePasswordConnectorsFake(
  engine: FakeEngine,
  initial: Partial<OnePasswordStatusView> = {},
): OnePasswordBackendState {
  const state: OnePasswordBackendState = {
    calls: [],
    status: {
      connected: false,
      mode: "disconnected",
      account_label: null,
      app_version: "8.12.0",
      auto_fill: false,
      active_leases: 0,
      detected_on_device: true,
      detected_platform: "darwin",
      pairing_error: null,
      ...initial,
    },
    pushStatus: (next) => {
      if (next) state.status = { ...state.status, ...next };
      const frame = {
        jsonrpc: "2.0",
        method: "profile.event",
        params: {
          type: "onepassword.status",
          status: structuredClone(state.status),
        },
      };
      for (const socket of engine.sockets) {
        Reflect.apply(socket.deliver, socket, [frame]);
      }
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
      state.calls.push({ method: "onepassword.device_detected", params });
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
    (
      params: {
        mode: OnePasswordConnectMode;
        account_label?: string | null;
        app_version?: string | null;
        auto_fill?: boolean;
      },
      { answer }: { answer: (res: unknown) => void },
    ) => {
      state.calls.push({ method: "onepassword.connect", params });
      state.status = {
        ...state.status,
        connected: true,
        mode: params.mode,
        account_label: params.account_label ?? "Personal & Work",
        app_version: params.app_version ?? state.status.app_version ?? null,
        auto_fill: params.auto_fill ?? state.status.auto_fill ?? false,
        pairing_error: null,
      };
      answer(structuredClone(state.status));
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.set_preference",
    (params: { auto_fill: boolean }, { answer }: { answer: (res: unknown) => void }) => {
      state.calls.push({ method: "onepassword.set_preference", params });
      state.status = {
        ...state.status,
        auto_fill: params.auto_fill,
      };
      answer(structuredClone(state.status));
    },
  );
  Reflect.set(
    engine.handlers,
    "onepassword.disconnect",
    (_params: unknown, { answer }: { answer: (res: unknown) => void }) => {
      state.calls.push({ method: "onepassword.disconnect", params: {} });
      state.status = {
        ...state.status,
        connected: false,
        mode: "disconnected",
        account_label: null,
        active_leases: 0,
        pairing_error: null,
      };
      answer(structuredClone(state.status));
    },
  );
  return state;
}

const MAC_DETECT: OnePasswordDeviceDetection = {
  detected: true,
  platform: "darwin",
  app_path: "/Applications/1Password.app",
  app_version: "8.12.0",
  cli_path: "/opt/homebrew/bin/op",
  cli_available: true,
};

it("connects 1Password from Connectors, toggles Ask before each login (auto_fill), shows active leases, and disconnects cleanly", async () => {
  const engine = new FakeEngine();
  const fake = setupOnePasswordConnectorsFake(engine, { active_leases: 0 });
  const detect = vi.fn(async () => MAC_DETECT);

  const { user } = await openMainWindow({
    engine,
    platform: "darwin",
    bridge: { onepassword: { detect } },
  });

  await railTo(user, /^Connectors/);

  await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), "1Password");
  await user.click(await screen.findByRole("button", { name: "Connect 1Password" }));

  const drawer = await screen.findByRole("dialog", { name: "1Password" });
  expect(within(drawer).getByText(/8\.12\.0/)).toBeVisible();
  expect(within(drawer).getByText(/macOS/)).toBeVisible();
  expect(within(drawer).getByText(/No shared vault required/i)).toBeVisible();

  await user.click(within(drawer).getByRole("button", { name: "Connect 1Password" }));
  await waitFor(() =>
    expect(fake.calls.some((call) => call.method === "onepassword.connect")).toBe(true),
  );

  // Move to Connected section and open Manage drawer with active leases pushed via profile event.
  fake.pushStatus({ active_leases: 2 });
  await user.clear(screen.getByRole("searchbox", { name: "Search connectors" }));
  const connectedTile = within(
    await screen.findByRole("region", { name: /^(Connected|Needs you)$/ }),
  ).getByRole("article", { name: "1Password" });
  expect(connectedTile.querySelector("[data-onepassword-mark]")).not.toBeNull();
  await user.click(within(connectedTile).getByRole("button", { name: "Manage 1Password" }));

  const manage = await screen.findByRole("dialog", { name: "1Password" });
  expect(within(manage).getByText(/2 active/i)).toBeVisible();

  const askToggle = within(manage).getByRole("switch", { name: "Ask before each login" });
  expect(askToggle).toHaveAttribute("aria-checked", "true");
  await user.click(askToggle);
  await waitFor(() =>
    expect(fake.calls).toContainEqual({
      method: "onepassword.set_preference",
      params: { auto_fill: true },
    }),
  );
  await waitFor(() => expect(askToggle).toHaveAttribute("aria-checked", "false"));

  // Disconnect through ConfirmDisconnect cleanly and immediately return to Disconnected.
  await user.click(within(manage).getByRole("button", { name: "Disconnect" }));
  const confirm = await screen.findByRole("dialog", { name: "Disconnect 1Password?" });
  await user.click(within(confirm).getByRole("button", { name: "Keep it connected" }));
  expect(fake.calls.some((call) => call.method === "onepassword.disconnect")).toBe(false);

  await user.click(
    within(screen.getByRole("dialog", { name: "1Password" })).getByRole("button", {
      name: "Disconnect",
    }),
  );
  await user.click(
    within(await screen.findByRole("dialog", { name: "Disconnect 1Password?" })).getByRole(
      "button",
      { name: "Disconnect" },
    ),
  );

  await waitFor(() =>
    expect(fake.calls.some((call) => call.method === "onepassword.disconnect")).toBe(true),
  );
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "1Password" })).toBeNull());
  expect(screen.queryByRole("button", { name: "Manage 1Password" })).toBeNull();
  expect(
    within(screen.getByRole("region", { name: "Add an app" })).getByRole("button", {
      name: "Connect 1Password",
    }),
  ).toBeVisible();
});

it("recovers from a pairing error in OnePasswordManage", async () => {
  const engine = new FakeEngine();
  const fake = setupOnePasswordConnectorsFake(engine, {
    connected: true,
    mode: "local_desktop_relay",
    account_label: "Work",
    pairing_error: "1Password browser relay needs re-pairing.",
  });

  const { user } = await openMainWindow({
    engine,
    bridge: { onepassword: { detect: async () => MAC_DETECT } },
  });

  await railTo(user, /^Connectors/);

  const card = within(
    await screen.findByRole("region", { name: /^(Connected|Needs you)$/ }),
  ).getByRole("article", { name: /1Password/ });
  await user.click(within(card).getByRole("button", { name: "Manage 1Password" }));

  const manage = await screen.findByRole("dialog", { name: "1Password" });
  expect(within(manage).getByRole("alert")).toHaveTextContent(
    "1Password browser relay needs re-pairing.",
  );
  await user.click(within(manage).getByRole("button", { name: "Reconnect 1Password" }));

  await waitFor(() =>
    expect(fake.calls.some((call) => call.method === "onepassword.connect")).toBe(true),
  );
  await waitFor(() => expect(fake.status.pairing_error).toBeNull());
});

it("shows compact 1Password zero-shared-vault status strip in Settings › Vault and navigates to Connectors", async () => {
  const engine = new FakeEngine();
  setupOnePasswordConnectorsFake(engine, {
    connected: true,
    mode: "brokered_oauth",
    account_label: "Work",
  });

  const { user } = await openMainWindow({
    engine,
    bridge: { onepassword: { detect: async () => MAC_DETECT } },
  });

  await railTo(user, "Settings");
  await user.click(
    within(await screen.findByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Privacy and vault",
    }),
  );

  const strip = await screen.findByRole("region", { name: "1Password" });
  expect(within(strip).getByText(/without saving passwords in Atlas/i)).toBeVisible();
  await user.click(within(strip).getByRole("button", { name: "Open Connectors" }));

  expect(await screen.findByRole("searchbox", { name: "Search connectors" })).toBeVisible();
});
