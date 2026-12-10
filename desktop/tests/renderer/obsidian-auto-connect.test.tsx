// 1-click Obsidian auto-discovery in the Connectors Manage drawer.
import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { openMainWindow, railTo } from "./open-main-window";

describe("Obsidian 1-click auto-discovery drawer", () => {
  it("shows a single detected vault and connects it in one click without the folder picker", async () => {
    let connected = false;
    const discovered = [{ name: "Personal", path: "/Users/dana/Personal", open: true }];
    const connect = vi.fn(async (vaultPath?: string) => {
      connected = true;
      return {
        connected,
        vault: vaultPath ?? "/Users/dana/Picked",
        problem: null,
        discovered,
      };
    });
    const { user } = await openMainWindow({
      platform: "darwin",
      bridge: {
        obsidian: {
          read: async () => ({
            connected,
            vault: connected ? "/Users/dana/Personal" : null,
            problem: null,
            discovered,
          }),
          connect,
          disconnect: async () => ({ connected: false, vault: null, problem: null, discovered }),
        },
      },
    });

    await railTo(user, /^Connectors/);
    await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), "Obs");
    await user.click(await screen.findByRole("button", { name: "Connect Obsidian" }));
    const drawer = await screen.findByRole("dialog", { name: "Obsidian" });

    expect(drawer).toHaveTextContent("Personal");
    expect(drawer).toHaveTextContent("/Users/dana/Personal");
    expect(
      within(drawer).getByRole("button", { name: "Choose another folder" }),
    ).toBeInTheDocument();

    await user.click(within(drawer).getByRole("button", { name: "Connect Personal" }));
    expect(connect).toHaveBeenCalledWith("/Users/dana/Personal");
  });

  it("lists multiple detected vaults and lets the user connect any one in one click", async () => {
    let active: string | null = null;
    const discovered = [
      { name: "Work", path: "/Users/dana/Work", open: true },
      { name: "Journal", path: "/Users/dana/Journal", open: false },
    ];
    const connect = vi.fn(async (vaultPath?: string) => {
      active = vaultPath ?? "/Users/dana/Picked";
      return { connected: true, vault: active, problem: null, discovered };
    });
    const { user } = await openMainWindow({
      platform: "darwin",
      bridge: {
        obsidian: {
          read: async () => ({
            connected: active !== null,
            vault: active,
            problem: null,
            discovered,
          }),
          connect,
          disconnect: async () => ({ connected: false, vault: null, problem: null, discovered }),
        },
      },
    });

    await railTo(user, /^Connectors/);
    await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), "Obs");
    await user.click(await screen.findByRole("button", { name: "Connect Obsidian" }));
    const drawer = await screen.findByRole("dialog", { name: "Obsidian" });

    expect(drawer).toHaveTextContent("Work");
    expect(drawer).toHaveTextContent("Journal");
    await user.click(within(drawer).getByRole("button", { name: "Connect Journal" }));
    expect(connect).toHaveBeenCalledWith("/Users/dana/Journal");
  });

  it("offers Choose another folder to open the manual picker", async () => {
    const discovered = [{ name: "Work", path: "/Users/dana/Work", open: true }];
    const connect = vi.fn(async (vaultPath?: string) => ({
      connected: true,
      vault: vaultPath ?? "/Users/dana/Manual",
      problem: null,
      discovered,
    }));
    const { user } = await openMainWindow({
      platform: "darwin",
      bridge: {
        obsidian: {
          read: async () => ({ connected: false, vault: null, problem: null, discovered }),
          connect,
          disconnect: async () => ({ connected: false, vault: null, problem: null, discovered }),
        },
      },
    });

    await railTo(user, /^Connectors/);
    await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), "Obs");
    await user.click(await screen.findByRole("button", { name: "Connect Obsidian" }));
    const drawer = await screen.findByRole("dialog", { name: "Obsidian" });

    await user.click(within(drawer).getByRole("button", { name: "Choose another folder" }));
    expect(connect).toHaveBeenCalledWith();
  });
});
