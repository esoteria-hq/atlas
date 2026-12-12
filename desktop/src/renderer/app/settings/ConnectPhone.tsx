import { useState } from "react";
import type { AtlasBridge } from "../../../preload/bridge";
import { type PairedDevice, phoneAddress, type PhoneCode } from "../../../shared/phone-pairing";
import { usePairedDevices } from "../../api/phone-pairing";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { clockOf } from "../../lib/time";
import { useOffline } from "../../store/reach";
import { useTimer } from "../../lib/timers";
import { QrCode } from "./QrCode";
import { CARD, Confirm, FIELD, NOTE, NotReady, Row, ROWS } from "./settings-parts";

type Bridge = NonNullable<AtlasBridge["phonePairing"]>;
type Step =
  | { at: "address"; error?: string }
  | { at: "asking" }
  | { at: "scan"; ticket: PhoneCode; known: Set<string> };

export function ConnectPhone({ bridge, address }: { bridge: Bridge; address: string }) {
  const [input, setInput] = useState(() => phoneAddress(address) ?? "");
  const [step, setStep] = useState<Step>({ at: "address" });
  const expiry = useTimer();
  const read = usePairedDevices(bridge, address, step.at === "scan");
  const stale = useOutOfDate([read]);
  const url = phoneAddress(input);
  const issue = async () => {
    if (!url || step.at === "asking" || !read.data?.canManage) return;
    const known = new Set(read.data.devices.map((device) => device.id));
    setStep({ at: "asking" });
    const issued = await attempt(bridge.issue(url));
    if (!issued.ok) {
      setStep({
        at: "address",
        error: "Atlas couldn't make a Connect code. Check your connection and try again.",
      });
      return;
    }
    const ticket = issued.value;
    setStep({ at: "scan", ticket, known });
    expiry.start(Math.max(0, ticket.expiresAt - Date.now()), () =>
      setStep((current) =>
        current.at === "scan" && current.ticket === ticket
          ? { at: "address", error: "This code expired. Show a new code to try again." }
          : current,
      ),
    );
  };

  if (!read.data) return <NotReady failed={read.isError} onRetry={() => void read.refetch()} />;
  if (!read.data.canManage)
    return (
      <p className={NOTE}>
        On the computer running Atlas, open Settings and choose Where Atlas runs to get a Connect
        code.
      </p>
    );

  const devices = read.data.devices;
  if (step.at === "scan" && devices.some((device) => !step.known.has(device.id)))
    setStep({ at: "address" });
  return (
    <>
      <div className={`${CARD} flex flex-wrap items-center gap-3 px-5 py-4`}>
        {step.at === "scan" ? (
          <ShowCode ticket={step.ticket} hide={() => setStep({ at: "address" })} />
        ) : (
          <>
            <p className="m-0 text-faint text-ink-3">
              {phoneAddress(address)
                ? "Use the HTTPS address your phone can reach."
                : "Your phone can't use this computer's local address. Enter the HTTPS address of this Atlas on your network or Tailscale."}
            </p>
            <form
              className="flex w-full flex-wrap items-center gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                void issue();
              }}
            >
              <input
                aria-label="Atlas HTTPS address"
                placeholder="https://atlas.example.com"
                className={`${FIELD} min-w-0 flex-1`}
                spellCheck={false}
                autoComplete="off"
                value={input}
                disabled={step.at === "asking"}
                onChange={(event) => {
                  setInput(event.target.value);
                  setStep({ at: "address" });
                }}
              />
              <Button type="submit" size="sm" disabled={!url || step.at === "asking"}>
                {step.at === "asking" ? "Making code…" : "Show QR code"}
              </Button>
            </form>
            {input.trim() && !url ? (
              <p role="alert" className={NOTE}>
                Use your Atlas HTTPS address. Leave out passwords, anything after ? or #, and
                addresses like localhost.
              </p>
            ) : step.at === "address" && step.error ? (
              <p role="alert" className={NOTE}>
                {step.error}
              </p>
            ) : null}
          </>
        )}
      </div>
      {stale && <OutOfDateNote />}
      {devices.length > 0 && (
        <ul className={ROWS} aria-label="Connected devices" aria-live="polite">
          {devices.map((device) => (
            <Device
              key={device.id}
              device={device}
              bridge={bridge}
              refresh={() => void read.refetch()}
            />
          ))}
        </ul>
      )}
    </>
  );
}

function Device({
  device,
  bridge,
  refresh,
}: {
  device: PairedDevice;
  bridge: Bridge;
  refresh: () => void;
}) {
  const [action, setAction] = useState<"idle" | "confirm" | "disconnecting">("idle");
  const offline = useOffline();
  const disconnect = async () => {
    setAction("disconnecting");
    const result = await attempt(bridge.revoke(device.id));
    setAction("idle");
    toast(
      result.ok
        ? `${device.name} disconnected.`
        : "Atlas couldn't disconnect this device. Try again.",
    );
    refresh();
  };
  const time = Date.parse(device.createdAt);
  return (
    <Row
      title={device.name}
      sub={
        Number.isFinite(time)
          ? `Connected ${new Date(time).toLocaleString("en-US")}`
          : `Device ${device.id}`
      }
    >
      <Button
        size="sm"
        aria-label={`Disconnect ${device.name}`}
        disabled={offline}
        onClick={() => setAction("confirm")}
      >
        Disconnect
      </Button>
      {action !== "idle" && (
        <Confirm
          title={`Disconnect ${device.name}?`}
          keep="Keep connected"
          go="Disconnect"
          going="Disconnecting…"
          busy={action === "disconnecting"}
          offline={offline}
          onKeep={() => setAction("idle")}
          onGo={() => void disconnect()}
        >
          <p className="m-0 text-body">
            This device will lose access to Atlas. Your chats and other devices stay as they are.
          </p>
        </Confirm>
      )}
    </Row>
  );
}

function ShowCode({ ticket, hide }: { ticket: PhoneCode; hide: () => void }) {
  const copy = async () => {
    const copied = await window.atlas.clipboard?.writeText(ticket.code).catch(() => false);
    toast(copied ? "Connect code copied." : "Atlas couldn't copy the code. Try again.");
  };
  // Version 40 at error correction M holds up to 2,331 bytes. Long proxy paths can exceed it.
  const fits = ticket.code.length <= 2331;
  return (
    <>
      {fits && (
        <QrCode text={ticket.code} label="Scan in Atlas on your phone" className="size-[208px]" />
      )}
      <div className="flex min-w-[220px] flex-1 flex-col gap-3">
        <b className="text-body font-medium text-ink">In Atlas on your phone</b>
        <p className="m-0 text-faint text-ink-2">
          Choose Connect your own Atlas, then{" "}
          {fits
            ? "Scan QR code."
            : "paste the Connect code. This address is too long for a QR code."}
        </p>
        <p className="m-0 text-faint text-ink-3">
          Keep this code private. It works once and expires at {clockOf(ticket.expiresAt)}.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => void copy()}>
            Copy Connect code
          </Button>
          <Button size="sm" variant="ghost" onClick={hide}>
            Hide code
          </Button>
        </div>
      </div>
    </>
  );
}
