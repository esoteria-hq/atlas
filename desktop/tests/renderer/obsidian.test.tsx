// Obsidian is a tile on Productivity on Mac and Windows: its panel chooses the vault in the system's
// folder picker, and once connected, Manage shows the vault, changes it or disconnects.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { openMainWindow, railTo } from "./open-main-window";

for (const platform of ["darwin", "win32"]) {
  describe(`Obsidian on ${platform}`, () => {
    it("opens the vault picker, shows the chosen vault, then disconnects", async () => {
      let connected = false;
      const connect = vi.fn(async () => {
        connected = true;
        return { connected, vault: "/notes/Sales", problem: null };
      });
      const disconnect = vi.fn(async () => {
        connected = false;
        return { connected, vault: "/notes/Sales", problem: null };
      });
      const { user } = await openMainWindow({
        platform,
        bridge: {
          obsidian: {
            read: async () => ({
              connected,
              vault: connected ? "/notes/Sales" : null,
              problem: null,
            }),
            connect,
            disconnect,
          },
        },
      });
      await railTo(user, /^Connectors/);
      await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), "Obs");
      await user.click(await screen.findByRole("button", { name: "Connect Obsidian" }));
      const drawer = await screen.findByRole("dialog", { name: "Obsidian" });
      await user.click(within(drawer).getByRole("button", { name: "Choose your vault" }));
      expect(connect).toHaveBeenCalledOnce();

      await user.clear(screen.getByRole("searchbox", { name: "Search connectors" }));
      const tile = within(screen.getByRole("region", { name: "Connected" })).getByRole("article", {
        name: "Obsidian",
      });
      expect(tile).toHaveTextContent("/notes/Sales");
      await user.click(within(tile).getByRole("button", { name: "Manage Obsidian" }));
      const manage = await screen.findByRole("dialog", { name: "Obsidian" });
      expect(manage).toHaveTextContent("/notes/Sales");
      expect(within(manage).getByRole("button", { name: "Change vault" })).toBeInTheDocument();
      await user.click(within(manage).getByRole("button", { name: "Disconnect" }));
      await user.click(
        within(screen.getByRole("dialog", { name: "Disconnect Obsidian?" })).getByRole("button", {
          name: "Disconnect",
        }),
      );
      expect(disconnect).toHaveBeenCalledOnce();
      // With nothing else connected, Connected isn't drawn at all.
      await waitFor(() => expect(screen.queryByRole("region", { name: "Connected" })).toBeNull());
    });
  });
}
