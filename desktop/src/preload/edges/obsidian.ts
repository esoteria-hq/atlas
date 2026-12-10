// window.atlas.obsidian: the user's Obsidian vault on this computer. Main answers in
// main/device/local-connectors.ts.
import type { ObsidianConnectionState } from "../../contract/generated";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    obsidian: {
      read(): Promise<ObsidianConnectionState>;
      connect(vaultPath?: string): Promise<ObsidianConnectionState>;
      disconnect(): Promise<ObsidianConnectionState>;
    };
  }
}

export const obsidianEdge = edge("obsidian", {
  read: invoke("atlas:obsidian-state"),
  connect: invoke("atlas:obsidian-connect", 1),
  disconnect: invoke("atlas:obsidian-disconnect"),
});
