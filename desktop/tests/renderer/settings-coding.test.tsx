// Settings > Coding (coding_harness.read, set_default, save, remove): view built-in OpenCode and
// Pi, add an open-source ACP harness from a preset, set it as default, and remove it.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo } from "./open-main-window";

describe("Settings > Coding", () => {
  it("lists OpenCode and Pi, configures an ACP preset, sets default, and removes it", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "Coding");

    const defaultSelect = await within(section).findByRole("combobox", {
      name: "Default coding harness",
    });
    expect(defaultSelect).toHaveValue("atlas");
    const availableRegion = within(section).getByRole("region", { name: "Available harnesses" });
    expect(within(availableRegion).getByText("Atlas's coding agent")).toBeInTheDocument();
    expect(within(availableRegion).getByText("Pi")).toBeInTheDocument();
    expect(within(availableRegion).getByText("Not found")).toBeInTheDocument();

    // Configure Goose from the open-source ACP presets section.
    const presetsRegion = within(section).getByRole("region", { name: "Open-source ACP presets" });
    await user.click(within(presetsRegion).getByRole("button", { name: "Configure Goose" }));

    const drawer = await screen.findByRole("dialog", { name: "Add ACP harness" });
    expect(within(drawer).getByLabelText("Harness name")).toHaveValue("Goose");
    expect(within(drawer).getByLabelText("Harness ID")).toHaveValue("goose");
    expect(within(drawer).getByLabelText("Harness command")).toHaveValue("goose");
    expect(within(drawer).getByLabelText("Harness arguments")).toHaveValue("acp");
    expect(within(drawer).getByLabelText("Harness state folders")).toHaveValue(".config/goose");

    await user.click(within(drawer).getByRole("button", { name: "Save harness" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Add ACP harness" })).toBeNull();
    });

    // Switch default harness to the newly added Goose ACP harness.
    await user.selectOptions(defaultSelect, "acp:goose");
    await waitFor(() => {
      expect(defaultSelect).toHaveValue("acp:goose");
    });

    // Remove Goose and verify default reverts to Atlas's coding agent.
    const removeButton = within(section).getByRole("button", { name: "Remove Goose" });
    await user.click(removeButton);
    const confirmDialog = await screen.findByRole("dialog", { name: "Remove Goose?" });
    await user.click(within(confirmDialog).getByRole("button", { name: "Remove harness" }));

    await waitFor(() => {
      expect(defaultSelect).toHaveValue("atlas");
    });
  });

  it("shows Open Connectors shortcut when Commands is not connected", async () => {
    const engine = new FakeEngine();
    engine.codingHarnesses.computerConnected = false;
    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "Coding");

    expect(
      await within(section).findByRole("button", { name: "Open Connectors" }),
    ).toBeInTheDocument();
  });
});
