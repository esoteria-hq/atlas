// Atlas Code's repository picker menus: switching workspaces on the active machine inside a Code
// session (`RepoMenu`) and attaching a local or remote repository from any chat
// (`AttachRepoButton`).
import { memo, type ReactNode, useState } from "react";
import type { CodeSessionView } from "../../../contract/generated";
import { reason } from "../../api";
import { useCodeDevices, useCodeGitRepos, useConnectSshDevice } from "../../api/code-sessions";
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
import { baseName, Check, type CodeSessionPatch, MenuField } from "./CodeBranchMenu";

const shortRepoName = (codeSession: CodeSessionView): string => {
  const clean = (codeSession.repo ?? "").trim().replace(/\.git$/, "");
  if (clean) {
    const parts = clean.split("/").filter(Boolean);
    return parts.at(-1) ?? clean;
  }
  return baseName(codeSession.workspace_root);
};

export function RepoMenu({
  codeSession,
  targetDeviceId,
  pendingDeviceChange,
  onClearPending,
  onUpdate,
  onDetach,
}: {
  codeSession: CodeSessionView;
  targetDeviceId: string | null;
  pendingDeviceChange: boolean;
  onClearPending: () => void;
  onUpdate: (patch: CodeSessionPatch) => void;
  onDetach: () => void;
}): ReactNode {
  const [open, setOpen] = useState(false);
  const repos = useCodeGitRepos(null, open, targetDeviceId).data ?? [];
  const root = codeSession.workspace_root;
  const selectWorkspace = (path: string, close: () => void) => {
    const patch: CodeSessionPatch = { workspace_root: path };
    if (pendingDeviceChange) {
      if (targetDeviceId) patch.device_id = targetDeviceId;
      else patch.clear_device_id = true;
    }
    onClearPending();
    onUpdate(patch);
    close();
  };
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="picker" aria-label="Workspace" className="max-w-[180px]">
          <Icon name="folder" size="xs" />
          <span className="truncate" title={root}>
            {shortRepoName(codeSession)}
          </span>
          <Icon name="down" size="xs" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        aria-label="Workspace"
        align="start"
        collisionPadding={12}
        className="max-h-[min(480px,calc(100vh-100px))] min-w-[248px] max-w-[320px] overflow-y-auto"
      >
        {repos.map((repo) => (
          <DropdownMenuItem
            key={repo.path}
            onSelect={() => selectWorkspace(repo.path, () => setOpen(false))}
          >
            <Check on={!pendingDeviceChange && repo.path === root} />
            <span className="min-w-0 flex-1 truncate" title={repo.path}>
              {repo.name}
            </span>
            {repo.branch && <span className="text-faint text-ink-3">{repo.branch}</span>}
          </DropdownMenuItem>
        ))}
        {repos.length > 0 && <DropdownMenuSeparator />}
        <MenuField
          label="Workspace path"
          placeholder="/path/to/repo"
          action="Switch"
          onTake={(path) => selectWorkspace(path, () => setOpen(false))}
        />
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="quiet" onSelect={onDetach}>
          Detach repo
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Attach a repo from any chat: a recent one, or a typed path, on this computer or a connected
 * machine. */
export const AttachRepoButton = memo(function AttachRepoButton({
  onAttach,
  compact = false,
}: {
  onAttach: (workspaceRoot: string, deviceId?: string | null) => void;
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [connectingHost, setConnectingHost] = useState<string | null>(null);
  const deviceList = useCodeDevices(open).data;
  const connectSsh = useConnectSshDevice();
  const repos = useCodeGitRepos(null, open, selectedDeviceId).data ?? [];

  const devices = deviceList?.devices ?? [];
  const localEntry = devices.find((entry) => !entry.device_id || entry.kind === "local") ?? {
    device_id: null,
    name: "This computer",
    platform: "macos" as const,
    kind: "local" as const,
    online: true,
  };
  const remoteDevices = devices.filter((entry) => Boolean(entry.device_id));
  const availableSshHosts = (deviceList?.ssh_hosts ?? []).filter(
    (host) => !host.connected && host.status !== "connected",
  );
  const hasRemoteChoices =
    remoteDevices.length > 0 || availableSshHosts.length > 0 || selectedDeviceId !== null;

  const attach = (path: string) => {
    setOpen(false);
    if (selectedDeviceId) onAttach(path, selectedDeviceId);
    else onAttach(path);
  };

  const handleConnectSsh = (alias: string) => {
    if (connectSsh.isPending) return;
    setConnectingHost(alias);
    connectSsh.mutate(
      { host: alias },
      {
        onSuccess: (res) => {
          setConnectingHost(null);
          if ("device" in res) setSelectedDeviceId(res.device.device_id ?? null);
        },
        onError: (error) => {
          setConnectingHost(null);
          toast(`Atlas couldn't connect ${alias}: ${reason(error)}`);
        },
      },
    );
  };

  return (
    <span className="shrink-0 text-ink-3">
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            variant="picker"
            aria-label="Attach repo"
            className={cn("shrink-0", !compact && "max-w-[240px]")}
          >
            <Icon name="folder" size="xs" />
            Attach repo
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          aria-label="Attach repo"
          align="end"
          className="max-h-[min(480px,calc(100vh-100px))] min-w-[260px] max-w-[320px] overflow-y-auto"
        >
          {hasRemoteChoices && (
            <>
              <DropdownMenuItem variant="quiet" disabled>
                Machine
              </DropdownMenuItem>
              <div className="flex flex-col gap-0.5 px-1 pb-1">
                {[localEntry, ...remoteDevices].map((device) => {
                  const entryId = device.device_id ?? null;
                  const selected = entryId === selectedDeviceId;
                  return (
                    <button
                      key={entryId ?? "local"}
                      type="button"
                      data-raw="row"
                      aria-pressed={selected}
                      onClick={(event) => {
                        event.stopPropagation();
                        setSelectedDeviceId(entryId);
                      }}
                      className={cn(
                        "flex h-8 w-full min-w-0 items-center gap-2 rounded-[6px] px-2 text-left text-meta text-ink hover:bg-paper-3",
                        selected && "bg-paper-2",
                      )}
                    >
                      <Check on={selected} />
                      <span
                        aria-hidden="true"
                        className={cn(
                          "h-1.5 w-1.5 shrink-0 rounded-full",
                          device.online ? "bg-done" : "bg-ink-4",
                        )}
                      />
                      <span className="min-w-0 flex-1 truncate">{device.name}</span>
                    </button>
                  );
                })}
                {availableSshHosts.map((host) => (
                  <div
                    key={host.alias}
                    className="flex min-w-0 items-center gap-2 rounded-[6px] px-2 py-1 hover:bg-paper-3"
                  >
                    <Icon name="plug" size="xs" className="text-ink-3" />
                    <span className="min-w-0 flex-1 truncate text-meta text-ink-2">
                      {host.alias}
                    </span>
                    <Button
                      type="button"
                      variant="quiet"
                      size="sm"
                      disabled={connectSsh.isPending}
                      aria-label={`Connect ${host.alias}`}
                      onClick={(event) => {
                        event.stopPropagation();
                        handleConnectSsh(host.alias);
                      }}
                    >
                      {connectingHost === host.alias ? "Connecting…" : "Connect"}
                    </Button>
                  </div>
                ))}
              </div>
              <DropdownMenuSeparator />
            </>
          )}
          {repos.map((repo) => (
            <DropdownMenuItem key={repo.path} onSelect={() => attach(repo.path)}>
              <Icon name="folder" size="s" />
              <span className="min-w-0 flex-1 truncate" title={repo.path}>
                {repo.name}
              </span>
              {repo.branch && <span className="text-faint text-ink-3">{repo.branch}</span>}
            </DropdownMenuItem>
          ))}
          {repos.length > 0 && <DropdownMenuSeparator />}
          <MenuField
            label="Repo path"
            placeholder="/path/to/repo"
            action="Attach"
            onTake={attach}
          />
        </DropdownMenuContent>
      </DropdownMenu>
    </span>
  );
});
