// Orca-style multi-machine picker for Atlas Code: switch between this computer and connected
// remote devices, connect `~/.ssh/config` or ad-hoc SSH hosts in one click, or generate a
// copyable `atlas node` command to pair a headless machine.
import { type KeyboardEvent, type ReactNode, useState } from "react";
import type { CodeDeviceEntry, DevicePlatform, SshHostEntry } from "../../../contract/generated";
import { reason } from "../../api";
import {
  useCodeDevices,
  useConnectSshDevice,
  useCreateNodeCommand,
  useDisconnectSshDevice,
} from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";
import { Check, MenuField } from "./CodeBranchMenu";

const LOCAL_FALLBACK: CodeDeviceEntry = {
  device_id: null,
  name: "This computer",
  platform: "macos",
  kind: "local",
  online: true,
};

function platformLabel(platform: DevicePlatform): string {
  if (platform === "macos") return "macOS";
  if (platform === "linux") return "Linux";
  return "Windows";
}

function deviceBadge(device: CodeDeviceEntry): string | null {
  if (device.kind === "local") return null;
  const os = platformLabel(device.platform);
  if (device.kind === "ssh") return `${os} · SSH`;
  if (device.kind === "node") return `${os} · Node`;
  return os;
}

function sshHostSubtitle(host: SshHostEntry): string {
  const target = host.user ? `${host.user}@${host.hostname}` : host.hostname;
  return host.port && host.port !== 22 ? `${target}:${host.port}` : target;
}

export function CodeMachineMenu({
  deviceId,
  deviceName,
  onSelectDevice,
  align = "start",
  disabled = false,
  className,
}: {
  deviceId: string | null;
  deviceName?: string | null | undefined;
  onSelectDevice: (deviceId: string | null, deviceName: string) => void;
  align?: "start" | "end" | undefined;
  disabled?: boolean | undefined;
  className?: string | undefined;
}): ReactNode {
  const [open, setOpen] = useState(false);
  const [connectingHost, setConnectingHost] = useState<string | null>(null);
  const [disconnectingId, setDisconnectingId] = useState<string | null>(null);
  const [pairOpen, setPairOpen] = useState(false);
  const [nodeName, setNodeName] = useState("linux-node");
  const [generatedCommand, setGeneratedCommand] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const deviceList = useCodeDevices(true).data;
  const connectSsh = useConnectSshDevice();
  const disconnectSsh = useDisconnectSshDevice();
  const createNodeCommand = useCreateNodeCommand();

  const devices = deviceList?.devices ?? [];
  const sshHosts = deviceList?.ssh_hosts ?? [];
  const localEntry =
    devices.find((entry) => !entry.device_id || entry.kind === "local") ?? LOCAL_FALLBACK;
  const remoteDevices = devices.filter((entry) => Boolean(entry.device_id));
  const machineRows: CodeDeviceEntry[] = [localEntry, ...remoteDevices];
  const availableSshHosts = sshHosts.filter(
    (host) => !host.connected && host.status !== "connected",
  );

  const activeDevice = deviceId
    ? (remoteDevices.find((entry) => entry.device_id === deviceId) ?? null)
    : localEntry;
  const activeLabel = deviceId
    ? deviceName?.trim() || activeDevice?.name || deviceId
    : localEntry.name;
  const isRemote = deviceId !== null;
  const remoteOnline = activeDevice?.online ?? false;

  const handleConnectSsh = (host: string) => {
    const trimmed = host.trim();
    if (!trimmed || connectSsh.isPending) return;
    setConnectingHost(trimmed);
    connectSsh.mutate(
      { host: trimmed },
      {
        onSuccess: (res) => {
          setConnectingHost(null);
          if ("device" in res) {
            onSelectDevice(res.device.device_id ?? null, res.device.name);
          }
          setOpen(false);
        },
        onError: (error) => {
          setConnectingHost(null);
          toast(`Atlas couldn't connect ${trimmed}: ${reason(error)}`);
        },
      },
    );
  };

  const handleDisconnectSsh = (device: CodeDeviceEntry) => {
    const key = device.device_id ?? device.ssh_host ?? device.name;
    if (disconnectSsh.isPending) return;
    setDisconnectingId(key);
    disconnectSsh.mutate(
      {
        ...(device.ssh_host ? { host: device.ssh_host } : {}),
        ...(device.device_id ? { device_id: device.device_id } : {}),
      },
      {
        onSuccess: () => {
          setDisconnectingId(null);
        },
        onError: (error) => {
          setDisconnectingId(null);
          toast(`Atlas couldn't disconnect ${device.name}: ${reason(error)}`);
        },
      },
    );
  };

  const handleGenerateCommand = () => {
    const trimmed = nodeName.trim();
    if (!trimmed || createNodeCommand.isPending) return;
    createNodeCommand.mutate(
      { name: trimmed },
      {
        onSuccess: (res) => {
          if ("command" in res) {
            setGeneratedCommand(res.command);
            setCopied(false);
          }
        },
        onError: (error) => {
          toast(`Atlas couldn't generate a node command: ${reason(error)}`);
        },
      },
    );
  };

  const handleCopyCommand = () => {
    if (!generatedCommand) return;
    setCopied(true);
    void navigator.clipboard?.writeText(generatedCommand)?.catch(() => undefined);
  };

  const adHocConnecting =
    connectingHost !== null && !availableSshHosts.some((host) => host.alias === connectingHost);

  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="picker"
          aria-label="Machine"
          disabled={disabled}
          className={cn("max-w-[180px]", className)}
        >
          <Icon name="computer" size="xs" />
          {isRemote && (
            <span
              aria-hidden="true"
              data-machine-status={remoteOnline ? "online" : "offline"}
              className={cn(
                "h-1.5 w-1.5 shrink-0 rounded-full",
                remoteOnline ? "bg-done" : "bg-ink-4",
              )}
            />
          )}
          <span className="truncate" title={activeLabel}>
            {activeLabel}
          </span>
          <Icon name="down" size="xs" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        aria-label="Machine"
        align={align}
        collisionPadding={12}
        className="max-h-[min(480px,calc(100vh-100px))] min-w-[272px] max-w-[340px] overflow-y-auto"
      >
        <DropdownMenuItem variant="quiet" disabled>
          Machines
        </DropdownMenuItem>
        {machineRows.map((device) => {
          const entryId = device.device_id ?? null;
          const selected = entryId === (deviceId ?? null);
          const badge = deviceBadge(device);
          const canDisconnect = device.kind === "ssh" && device.online;
          const rowKey = entryId ?? "local";
          return (
            <div key={rowKey} className="flex min-w-0 items-center gap-0.5">
              <DropdownMenuItem
                className="min-w-0 flex-1"
                onSelect={() => {
                  onSelectDevice(entryId, device.name);
                  setOpen(false);
                }}
              >
                <Check on={selected} />
                <span
                  aria-hidden="true"
                  className={cn(
                    "h-1.5 w-1.5 shrink-0 rounded-full",
                    device.online ? "bg-done" : "bg-ink-4",
                  )}
                />
                <span className="min-w-0 flex-1 truncate" title={device.ssh_host ?? device.name}>
                  {device.name}
                </span>
                {badge && <span className="shrink-0 text-faint text-ink-3">{badge}</span>}
              </DropdownMenuItem>
              {canDisconnect && (
                <Button
                  type="button"
                  variant="faint"
                  size="icon-xs"
                  className="shrink-0"
                  aria-label={`Disconnect ${device.name}`}
                  title={`Disconnect ${device.name}`}
                  disabled={disconnectingId !== null}
                  onClick={(event) => {
                    event.stopPropagation();
                    handleDisconnectSsh(device);
                  }}
                >
                  <Icon name="x" size="xs" />
                </Button>
              )}
            </div>
          );
        })}

        <DropdownMenuSeparator />
        <DropdownMenuItem variant="quiet" disabled>
          SSH hosts
        </DropdownMenuItem>
        {availableSshHosts.map((host) => {
          const subtitle = sshHostSubtitle(host);
          const isConnecting = connectingHost === host.alias || host.status === "connecting";
          return (
            <div
              key={host.alias}
              data-ssh-host={host.alias}
              className="flex min-w-0 items-center gap-2 rounded-[6px] px-2.5 py-1.5 hover:bg-paper-3"
            >
              <Icon name="plug" size="xs" className="text-ink-3" />
              <div className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-meta text-ink">{host.alias}</span>
                <span
                  className="truncate font-mono text-faint text-ink-3"
                  title={host.error ? `${subtitle} (${host.error})` : subtitle}
                >
                  {subtitle}
                </span>
              </div>
              <Button
                type="button"
                variant="quiet"
                size="sm"
                className="shrink-0"
                disabled={connectSsh.isPending}
                aria-label={isConnecting ? `Connecting ${host.alias}` : `Connect ${host.alias}`}
                onClick={(event) => {
                  event.stopPropagation();
                  handleConnectSsh(host.alias);
                }}
              >
                {isConnecting ? "Connecting…" : "Connect"}
              </Button>
            </div>
          );
        })}
        <MenuField
          label="SSH host"
          placeholder="user@host or SSH alias"
          action={adHocConnecting ? "Connecting…" : "Connect"}
          disabled={connectSsh.isPending}
          onTake={handleConnectSsh}
        />

        <DropdownMenuSeparator />
        <div className="flex flex-col gap-1.5 px-1 pb-1">
          <button
            type="button"
            data-raw="row"
            aria-expanded={pairOpen}
            onClick={(event) => {
              event.stopPropagation();
              setPairOpen((was) => !was);
            }}
            className="flex h-8 w-full items-center gap-2 rounded-[6px] px-1.5 text-left text-faint text-ink-2 hover:bg-paper-3 hover:text-ink"
          >
            <Icon name="term" size="xs" className="text-ink-3" />
            <span className="min-w-0 flex-1 truncate">Pair headless node</span>
            <Icon name={pairOpen ? "down" : "chev"} size="xs" className="text-ink-3" />
          </button>
          {pairOpen && (
            <div className="flex flex-col gap-1.5 px-1 pb-0.5">
              <div className="flex items-center gap-1">
                <input
                  aria-label="Node name"
                  placeholder="linux-node"
                  value={nodeName}
                  disabled={createNodeCommand.isPending}
                  spellCheck={false}
                  autoComplete="off"
                  onChange={(event) => setNodeName(event.target.value)}
                  onKeyDown={(event: KeyboardEvent<HTMLInputElement>) => {
                    event.stopPropagation();
                    if (event.key !== "Enter") return;
                    event.preventDefault();
                    handleGenerateCommand();
                  }}
                  className="h-8 min-w-0 flex-1 rounded-[6px] bg-well px-2 text-meta text-ink outline-none placeholder:text-ink-3"
                />
                <Button
                  type="button"
                  variant="quiet"
                  size="sm"
                  disabled={createNodeCommand.isPending || !nodeName.trim()}
                  onClick={(event) => {
                    event.stopPropagation();
                    handleGenerateCommand();
                  }}
                >
                  {createNodeCommand.isPending ? "Generating…" : "Generate"}
                </Button>
              </div>
              {generatedCommand && (
                <div className="flex flex-col gap-1 rounded-[6px] border border-hair bg-paper-2 p-2">
                  <code className="block break-all font-mono text-faint text-ink select-all">
                    {generatedCommand}
                  </code>
                  <div className="flex justify-end">
                    <Button
                      type="button"
                      variant="quiet"
                      size="sm"
                      aria-label="Copy node command"
                      onClick={(event) => {
                        event.stopPropagation();
                        handleCopyCommand();
                      }}
                    >
                      <Icon name={copied ? "check" : "copy"} size="xs" />
                      {copied ? "Copied" : "Copy"}
                    </Button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
