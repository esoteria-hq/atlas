// The local Obsidian connection: a native vault picker, remembered per device, with no ingestion.
import { readdir, realpath } from "node:fs/promises";
import type { ObsidianConnectionState } from "../../contract/generated";

export interface VaultConnectionPorts {
  path(): string | undefined;
  connected(): boolean;
  chooseFolder(defaultPath?: string): Promise<string | undefined>;
  remember(path: string, connected: boolean): void;
  switched(): void;
}

export function vaultConnection(ports: VaultConnectionPorts) {
  const read = async (): Promise<ObsidianConnectionState> => {
    const path = ports.path();
    if (!ports.connected() || !path)
      return { connected: false, vault: path ?? null, problem: null };
    try {
      await readdir(path);
      return { connected: true, vault: path, problem: null };
    } catch {
      return {
        connected: true,
        vault: path,
        problem:
          "Atlas can't reach this vault. Check its location and folder access, or choose it again.",
      };
    }
  };
  return {
    read,
    async connect(): Promise<ObsidianConnectionState> {
      const chosen = await ports.chooseFolder(ports.path());
      if (!chosen) return read();
      const path = await realpath(chosen);
      await readdir(path);
      ports.remember(path, true);
      ports.switched();
      return read();
    },
    async disconnect(): Promise<ObsidianConnectionState> {
      const path = ports.path();
      if (path) ports.remember(path, false);
      ports.switched();
      return read();
    },
  };
}
