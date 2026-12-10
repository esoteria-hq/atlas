// The local Obsidian connection: auto-discovered vaults plus native picker, with no ingestion.
import { readdir, realpath } from "node:fs/promises";
import type { ObsidianConnectionState, ObsidianDiscoveredVault } from "../../contract/generated";

export interface VaultConnectionPorts {
  path(): string | undefined;
  connected(): boolean;
  chooseFolder(defaultPath?: string): Promise<string | undefined>;
  discover?(): Promise<ObsidianDiscoveredVault[]>;
  remember(path: string, connected: boolean): void;
  switched(): void;
}

export function vaultConnection(ports: VaultConnectionPorts) {
  const discovered = async (): Promise<ObsidianDiscoveredVault[]> => {
    try {
      return (await ports.discover?.()) ?? [];
    } catch {
      return [];
    }
  };
  const read = async (): Promise<ObsidianConnectionState> => {
    const path = ports.path();
    const vaults = await discovered();
    if (!ports.connected() || !path)
      return { connected: false, vault: path ?? null, problem: null, discovered: vaults };
    try {
      await readdir(path);
      return { connected: true, vault: path, problem: null, discovered: vaults };
    } catch {
      return {
        connected: true,
        vault: path,
        problem:
          "Atlas can't reach this vault. Check its location and folder access, or choose it again.",
        discovered: vaults,
      };
    }
  };
  const activate = async (folder: string): Promise<ObsidianConnectionState> => {
    const path = await realpath(folder);
    await readdir(path);
    ports.remember(path, true);
    ports.switched();
    return read();
  };
  return {
    read,
    async connect(vaultPath?: string): Promise<ObsidianConnectionState> {
      const vaults = await discovered();
      if (typeof vaultPath === "string" && vaultPath.length > 0) {
        const matched = vaults.find((entry) => entry.path === vaultPath);
        if (matched) {
          try {
            return await activate(matched.path);
          } catch {
            // Fall back to the native folder picker pre-opened here (e.g. macOS TCC grant).
            const granted = await ports.chooseFolder(matched.path);
            return granted ? activate(granted) : read();
          }
        }
      }
      const chosen = await ports.chooseFolder(ports.path() ?? vaults[0]?.path);
      return chosen ? activate(chosen) : read();
    },
    async disconnect(): Promise<ObsidianConnectionState> {
      const path = ports.path();
      if (path) ports.remember(path, false);
      ports.switched();
      return read();
    },
  };
}
