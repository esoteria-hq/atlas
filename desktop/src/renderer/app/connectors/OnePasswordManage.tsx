// The 1Password Connectors window: shows detected local app & platform, explains
// zero-shared-vault brokered access, connects, toggles Ask before each login (auto_fill), shows
// active 10-minute leases, recovers from pairing errors, and disconnects cleanly.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Connector } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import {
  connectOnePassword,
  DISCONNECTED_ONEPASSWORD_STATUS,
  disconnectOnePassword,
  type OnePasswordStatusView,
  setOnePasswordAutoFill,
  useLocalOnePasswordDetection,
  useOnePasswordStatus,
} from "../../api/onepassword";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import type { OnePasswordDeviceDetection } from "../../../shared/onepassword";
import { type Fact, FactRows, PANEL_BOX, PanelGroup, Problem } from "./connector-parts";
import { LocalPanel } from "./LocalPanel";
import { ConfirmDisconnect } from "./manage-panel";
import { useChange } from "./use-change";

const PLATFORM_LABELS: Readonly<Record<string, string>> = {
  darwin: "macOS",
  win32: "Windows",
  linux: "Linux",
};

function platformLabel(platform: string | null): string {
  if (!platform) return "Not detected";
  return PLATFORM_LABELS[platform] ?? platform;
}

export function OnePasswordManage({
  c,
  status: initialStatus,
  device: initialDevice,
  onClose,
}: {
  c: Connector;
  status: OnePasswordStatusView;
  device: OnePasswordDeviceDetection;
  onClose: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const liveStatusQuery = useOnePasswordStatus();
  const liveDeviceQuery = useLocalOnePasswordDetection();
  const status = liveStatusQuery.data ?? initialStatus ?? DISCONNECTED_ONEPASSWORD_STATUS;
  const device = liveDeviceQuery.data ?? initialDevice;

  const { busy, problem, run } = useChange(
    "Atlas couldn't reach 1Password settings right now. Try again.",
  );
  const [confirmingDisconnect, setConfirmingDisconnect] = useState(false);

  const detected = status.detected_on_device || device.detected;
  const version = status.app_version ?? device.app_version;
  const platform = status.detected_platform ?? device.platform;
  const mode = detected ? "local_desktop_relay" : "brokered_oauth";

  const handleConnect = () => {
    const wasConnected = status.connected;
    void run(
      () =>
        connectOnePassword(engine, queries, {
          mode,
          ...(version ? { app_version: version } : {}),
        }),
      (next) => {
        if (next.connected && !next.pairing_error) {
          toast("1Password is connected.");
          if (!wasConnected) onClose();
        }
      },
    );
  };

  const handleToggleAskBeforeLogin = () =>
    void run(
      () => setOnePasswordAutoFill(engine, queries, !status.auto_fill),
      (next) => {
        toast(
          next.auto_fill
            ? "Atlas can auto-fill within active 10-minute sessions."
            : "Atlas will ask before each login.",
        );
      },
    );

  const handleDisconnect = () =>
    void run(
      () => disconnectOnePassword(engine, queries),
      () => {
        toast("1Password is disconnected.");
        onClose();
      },
    );

  if (confirmingDisconnect) {
    return (
      <ConfirmDisconnect
        name={c.name}
        blocked={busy ? {} : null}
        going={busy}
        onKeep={() => setConfirmingDisconnect(false)}
        onDisconnect={handleDisconnect}
      >
        <p className="m-0 text-body">
          Atlas revokes active 10-minute 1Password login leases and stops brokered fills. Nothing in
          your 1Password app changes.
        </p>
        <p className="m-0 text-faint text-ink-3">You can reconnect at any time.</p>
        <Problem text={problem} />
      </ConfirmDisconnect>
    );
  }

  const cliFact: Fact = ["computer", "CLI", device.cli_path ?? "op detected"];
  const activeLeases = status.active_leases ?? 0;
  const leaseFact: Fact = [
    "clock",
    "Active leases",
    activeLeases > 0
      ? `${activeLeases} active 10-min ${activeLeases === 1 ? "lease" : "leases"}`
      : "None active",
  ];
  const deviceFacts: Fact[] = [
    [
      "shield",
      "App status",
      detected
        ? `Detected on ${platformLabel(platform)}${version ? ` (v${version})` : ""}`
        : "Not found on this computer",
    ],
    ...(device.cli_available ? [cliFact] : []),
    ...(status.connected ? [leaseFact] : []),
  ];

  const foot = status.connected ? (
    <div className="flex w-full items-center justify-between gap-2">
      {status.pairing_error && (
        <Button variant="primary" disabled={busy} onClick={handleConnect}>
          Reconnect 1Password
        </Button>
      )}
      <Button
        variant="sever"
        className="ml-auto"
        disabled={busy}
        onClick={() => setConfirmingDisconnect(true)}
      >
        Disconnect
      </Button>
    </div>
  ) : (
    <Button variant="primary" disabled={busy} onClick={handleConnect}>
      Connect 1Password
    </Button>
  );

  return (
    <LocalPanel
      c={c}
      problem={problem ?? status.pairing_error ?? null}
      onClose={onClose}
      foot={foot}
    >
      <PanelGroup label="This device">
        <FactRows rows={deviceFacts} />
        {!detected && (
          <p className="m-0 text-meta text-ink-2">
            Install 1Password 8.12+ for macOS, Windows, or Linux to pair locally, or connect to
            approve logins with browser handoff.
          </p>
        )}
      </PanelGroup>

      {status.pairing_error && (
        <PanelGroup label="Reconnect steps">
          <p className="m-0 text-meta text-ink-2">
            Unlock the 1Password app and enable the browser extension relay, then click Reconnect
            1Password.
          </p>
        </PanelGroup>
      )}

      {status.connected && (
        <PanelGroup label="Approval settings">
          <div className={PANEL_BOX}>
            <div className="flex items-center justify-between gap-3 px-4 py-3">
              <div className="min-w-0">
                <p className="m-0 text-body text-ink">Ask before each login</p>
                <p className="m-0 text-faint text-ink-3">
                  When off, approved 10-minute sessions can fill matching sites automatically.
                </p>
              </div>
              <Switch
                on={!status.auto_fill}
                disabled={busy}
                onFlip={handleToggleAskBeforeLogin}
                label="Ask before each login"
              />
            </div>
          </div>
        </PanelGroup>
      )}
    </LocalPanel>
  );
}
