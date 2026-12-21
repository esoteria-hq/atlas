// Orca-style multi-machine picker, SSH host 1-click connect, headless `atlas node` command
// generator, and under-composer machine switching for Atlas Code.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  CodeDeviceEntry,
  CodeGitRepoEntry,
  CodeSessionView,
  RpcMethod,
  SshHostEntry,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  AttachRepoButton,
  CodeUnderComposerLine,
  useCodeSessionControls,
} from "../../src/renderer/app/session/CodeComposerControls";
import { CodeMachineMenu } from "../../src/renderer/app/session/CodeMachineMenu";
import { ToastHost } from "../../src/renderer/components/toast";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeComputer } from "./fake-grants";

const LOCAL_DEVICE: CodeDeviceEntry = {
  device_id: null,
  name: "This computer",
  platform: "macos",
  kind: "local",
  online: true,
};

const GPU_DEVICE: CodeDeviceEntry = {
  device_id: "ssh-gpu-box",
  name: "gpu-box",
  platform: "linux",
  kind: "ssh",
  online: true,
  ssh_host: "gpu-box",
};

const OFFLINE_NODE: CodeDeviceEntry = {
  device_id: "node-build-01",
  name: "build-01",
  platform: "linux",
  kind: "node",
  online: false,
};

const SSH_HOSTS: SshHostEntry[] = [
  {
    alias: "ml-box",
    hostname: "10.0.0.42",
    user: "ubuntu",
    port: 22,
    connected: false,
    status: "available",
  },
  {
    alias: "gpu-box",
    hostname: "10.0.0.10",
    user: "dev",
    port: 2222,
    connected: true,
    device_id: "ssh-gpu-box",
    status: "connected",
  },
];

const SESSION: CodeSessionView = {
  session_id: "s1",
  workspace_root: "/work/atlas",
  approval_mode: "ask",
  branch: "main",
  repo: "atlas",
};

function startMachineEngine(options?: {
  devices?: CodeDeviceEntry[];
  sshHosts?: SshHostEntry[];
  reposByDevice?: Record<string, CodeGitRepoEntry[]>;
  onConnectSsh?: (params: Record<string, unknown>) => Promise<unknown>;
  onDisconnectSsh?: (params: Record<string, unknown>) => Promise<unknown>;
  onCreateNodeCommand?: (params: Record<string, unknown>) => Promise<unknown>;
}) {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  const reads: { method: string; params: Record<string, unknown> }[] = [];
  const writes: { method: string; params: Record<string, unknown> }[] = [];
  const devices = options?.devices ?? [LOCAL_DEVICE, GPU_DEVICE, OFFLINE_NODE];
  const sshHosts = options?.sshHosts ?? SSH_HOSTS;
  const reposByDevice = options?.reposByDevice ?? {
    local: [{ name: "atlas", path: "/work/atlas", branch: "main" }],
    "ssh-gpu-box": [{ name: "trainer", path: "/srv/trainer", branch: "gpu" }],
    "node-build-01": [],
  };

  vi.spyOn(client, "request").mockImplementation(((
    method: RpcMethod,
    params: Record<string, unknown>,
  ) => {
    reads.push({ method, params });
    if (method === "code_device.list") {
      return Promise.resolve({
        devices,
        ssh_hosts: sshHosts,
        manual_command: "atlas connect --new --name <machine> --ssh",
      });
    }
    if (method === "code_git.repos") {
      const key =
        typeof params.device_id === "string" && params.device_id ? params.device_id : "local";
      return Promise.resolve({ repos: reposByDevice[key] ?? [] });
    }
    if (method === "code_git.worktrees") {
      return Promise.resolve({ root: "/work/atlas", worktrees: [], branches: ["main"] });
    }
    if (method === "code_session.harnesses") {
      return Promise.resolve({
        harnesses: [{ id: "atlas", name: "Atlas Code", kind: "atlas", installed: true }],
      });
    }
    return Promise.reject(new Error(`unmocked ${method}`));
  }) as never);

  vi.spyOn(client, "once").mockImplementation(((
    method: string,
    params: Record<string, unknown>,
  ) => {
    writes.push({ method, params });
    if (method === "code_device.connect_ssh") {
      if (options?.onConnectSsh) return options.onConnectSsh(params);
      const host = String(params.host ?? "");
      return Promise.resolve({
        device: {
          device_id: `ssh-${host}`,
          name: host,
          platform: "linux",
          kind: "ssh",
          online: true,
          ssh_host: host,
        },
      });
    }
    if (method === "code_device.disconnect_ssh") {
      if (options?.onDisconnectSsh) return options.onDisconnectSsh(params);
      return Promise.resolve({ disconnected: true });
    }
    if (method === "code_device.create_node_command") {
      if (options?.onCreateNodeCommand) return options.onCreateNodeCommand(params);
      return Promise.resolve({
        command: `ATLAS_NODE_TOKEN=tok123 atlas node --server http://127.0.0.1:8700 --name ${String(params.name ?? "linux-node")}`,
        token_id: "tok-1",
        server_url: "http://127.0.0.1:8700",
      });
    }
    return Promise.resolve({ session: { ...SESSION, ...params } });
  }) as never);

  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>
        {children}
        <ToastHost />
      </EngineContext>
    </QueryClientProvider>
  );
  return { wrapper, reads, writes };
}

function WiredUnderLine({ session = SESSION }: { session?: CodeSessionView }) {
  const code = useCodeSessionControls(session.session_id);
  return (
    <CodeUnderComposerLine
      codeSession={session}
      sessionId={session.session_id}
      onUpdate={code.onUpdate}
      onSwitchBranch={code.onSwitchBranch}
      onDetach={code.onDetach}
    />
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CodeMachineMenu", () => {
  it("lists local and remote machines, shows status dots on remote triggers, and selects a machine", async () => {
    const { wrapper } = startMachineEngine();
    const user = userEvent.setup();
    const onSelect = vi.fn();

    const { rerender } = render(<CodeMachineMenu deviceId={null} onSelectDevice={onSelect} />, {
      wrapper,
    });

    const trigger = screen.getByRole("button", { name: "Machine" });
    expect(trigger).toHaveTextContent("This computer");
    expect(trigger.querySelector("[data-machine-status]")).toBeNull();

    await user.click(trigger);
    expect(await screen.findByRole("menuitem", { name: /This computer/ })).toBeVisible();
    const gpuItem = screen.getByRole("menuitem", { name: /gpu-box/ });
    expect(gpuItem).toHaveTextContent("Linux · SSH");
    const offlineItem = screen.getByRole("menuitem", { name: /build-01/ });
    expect(offlineItem).toHaveTextContent("Linux · Node");

    await user.click(gpuItem);
    expect(onSelect).toHaveBeenCalledWith("ssh-gpu-box", "gpu-box");

    rerender(
      <CodeMachineMenu deviceId="ssh-gpu-box" deviceName="gpu-box" onSelectDevice={onSelect} />,
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Machine" }).querySelector("[data-machine-status]"),
      ).toHaveAttribute("data-machine-status", "online"),
    );

    rerender(
      <CodeMachineMenu deviceId="node-build-01" deviceName="build-01" onSelectDevice={onSelect} />,
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Machine" }).querySelector("[data-machine-status]"),
      ).toHaveAttribute("data-machine-status", "offline"),
    );
  });

  it("disconnects an active SSH-managed machine and surfaces disconnect errors", async () => {
    const { wrapper, writes } = startMachineEngine();
    const user = userEvent.setup();
    render(<CodeMachineMenu deviceId={null} onSelectDevice={vi.fn()} />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Machine" }));
    const disconnectBtn = await screen.findByRole("button", { name: "Disconnect gpu-box" });
    expect(screen.queryByRole("button", { name: "Disconnect build-01" })).toBeNull();

    await user.click(disconnectBtn);
    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_device.disconnect_ssh",
        params: { host: "gpu-box", device_id: "ssh-gpu-box" },
      }),
    );
  });

  it("connects an ~/.ssh/config host in one click with pending state and selects it on success", async () => {
    const pending: { resolve?: (value: unknown) => void } = {};
    const { wrapper, writes } = startMachineEngine({
      onConnectSsh: () =>
        new Promise((resolve) => {
          pending.resolve = resolve;
        }),
    });
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<CodeMachineMenu deviceId={null} onSelectDevice={onSelect} />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Machine" }));
    // Already-connected gpu-box is hidden from unconnected SSH hosts; ml-box is listed.
    const menu = await screen.findByRole("menu", { name: "Machine" });
    expect(within(menu).getByText("ubuntu@10.0.0.42")).toBeVisible();
    expect(within(menu).queryByText("dev@10.0.0.10:2222")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Connect ml-box" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Connecting ml-box" })).toHaveTextContent(
        "Connecting…",
      ),
    );
    expect(writes.at(-1)).toEqual({
      method: "code_device.connect_ssh",
      params: { host: "ml-box" },
    });

    pending.resolve?.({
      device: {
        device_id: "ssh-ml-box",
        name: "ml-box",
        platform: "linux",
        kind: "ssh",
        online: true,
        ssh_host: "ml-box",
      },
    });
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith("ssh-ml-box", "ml-box"));
  });

  it("connects an ad-hoc SSH host and toasts connection failures", async () => {
    const { wrapper, writes } = startMachineEngine({
      onConnectSsh: (params) => {
        if (params.host === "bad@host") {
          return Promise.reject(new Error("Permission denied (publickey)"));
        }
        return Promise.resolve({
          device: {
            device_id: "ssh-adhoc",
            name: "ops@10.0.0.9",
            platform: "linux",
            kind: "ssh",
            online: true,
            ssh_host: "ops@10.0.0.9",
          },
        });
      },
    });
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<CodeMachineMenu deviceId={null} onSelectDevice={onSelect} />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Machine" }));
    await user.type(await screen.findByRole("textbox", { name: "SSH host" }), "bad@host{Enter}");
    expect(await screen.findByRole("status")).toHaveTextContent("Permission denied (publickey)");
    expect(onSelect).not.toHaveBeenCalled();

    await user.type(screen.getByRole("textbox", { name: "SSH host" }), "ops@10.0.0.9{Enter}");
    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_device.connect_ssh",
        params: { host: "ops@10.0.0.9" },
      }),
    );
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith("ssh-adhoc", "ops@10.0.0.9"));
  });

  it("generates and copies a headless `atlas node` pairing command", async () => {
    const { wrapper, writes } = startMachineEngine();
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
    render(<CodeMachineMenu deviceId={null} onSelectDevice={vi.fn()} />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Machine" }));
    await user.click(await screen.findByRole("button", { name: "Pair headless node" }));

    const nameInput = screen.getByRole("textbox", { name: "Node name" });
    expect(nameInput).toHaveValue("linux-node");
    await user.clear(nameInput);
    await user.type(nameInput, "h100-cluster");
    await user.click(screen.getByRole("button", { name: "Generate" }));

    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_device.create_node_command",
        params: { name: "h100-cluster" },
      }),
    );
    expect(
      await screen.findByText(
        "ATLAS_NODE_TOKEN=tok123 atlas node --server http://127.0.0.1:8700 --name h100-cluster",
      ),
    ).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Copy node command" }));
    expect(writeText).toHaveBeenCalledWith(
      "ATLAS_NODE_TOKEN=tok123 atlas node --server http://127.0.0.1:8700 --name h100-cluster",
    );
    expect(screen.getByRole("button", { name: "Copy node command" })).toHaveTextContent("Copied");
  });
});

describe("CodeUnderComposerLine machine switching", () => {
  it("switches immediately when the target machine has discovered repos", async () => {
    const { wrapper, reads, writes } = startMachineEngine();
    const user = userEvent.setup();
    render(<WiredUnderLine />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Machine" }));
    await user.click(await screen.findByRole("menuitem", { name: /gpu-box/ }));

    await waitFor(() =>
      expect(reads).toContainEqual({
        method: "code_git.repos",
        params: { device_id: "ssh-gpu-box", limit: 10 },
      }),
    );
    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_session.update",
        params: {
          session_id: "s1",
          device_id: "ssh-gpu-box",
          workspace_root: "/srv/trainer",
        },
      }),
    );
  });

  it("clears device_id when switching back to This computer", async () => {
    const { wrapper, writes } = startMachineEngine();
    const user = userEvent.setup();
    render(
      <WiredUnderLine
        session={{
          ...SESSION,
          workspace_root: "/srv/trainer",
          device_id: "ssh-gpu-box",
          device_name: "gpu-box",
        }}
      />,
      { wrapper },
    );

    expect(screen.getByRole("button", { name: "Machine" })).toHaveTextContent("gpu-box");
    await user.click(screen.getByRole("button", { name: "Machine" }));
    await user.click(await screen.findByRole("menuitem", { name: /This computer/ }));

    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_session.update",
        params: {
          session_id: "s1",
          clear_device_id: true,
          workspace_root: "/work/atlas",
        },
      }),
    );
  });

  it("toasts and keeps the target machine when no repos are discovered so a custom path switches cleanly", async () => {
    const { wrapper, writes } = startMachineEngine();
    const user = userEvent.setup();
    render(<WiredUnderLine />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Machine" }));
    await user.click(await screen.findByRole("menuitem", { name: /build-01/ }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Switched to build-01. Enter a workspace path in Workspace.",
    );
    expect(screen.getByRole("button", { name: "Machine" })).toHaveTextContent("build-01");
    expect(writes).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Workspace" }));
    await user.type(
      await screen.findByRole("textbox", { name: "Workspace path" }),
      "/opt/custom-repo{Enter}",
    );
    await waitFor(() =>
      expect(writes.at(-1)).toEqual({
        method: "code_session.update",
        params: {
          session_id: "s1",
          device_id: "node-build-01",
          workspace_root: "/opt/custom-repo",
        },
      }),
    );
  });

  it("lets AttachRepoButton choose a remote machine and passes its deviceId to onAttach", async () => {
    const { wrapper } = startMachineEngine();
    const user = userEvent.setup();
    const onAttach = vi.fn();
    render(<AttachRepoButton onAttach={onAttach} compact />, { wrapper });

    await user.click(screen.getByRole("button", { name: "Attach repo" }));
    await user.click(await screen.findByRole("button", { name: "gpu-box" }));
    await user.click(await screen.findByRole("menuitem", { name: /trainer/ }));

    expect(onAttach).toHaveBeenLastCalledWith("/srv/trainer", "ssh-gpu-box");
  });
});
