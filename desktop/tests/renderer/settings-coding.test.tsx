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

    const atlasRadio = await within(section).findByRole("radio", {
      name: "Use Atlas's coding agent as default",
    });
    expect(atlasRadio).toHaveAttribute("aria-checked", "true");
    expect(within(section).getByText("Pi")).toBeInTheDocument();
    expect(within(section).getByText("Not found")).toBeInTheDocument();

    await user.click(within(section).getByRole("button", { name: "Add harness" }));
    const drawer = await screen.findByRole("dialog", { name: "Add coding harness" });
    await user.click(within(drawer).getByRole("button", { name: "Goose" }));
    expect(within(drawer).getByLabelText("Harness name")).toHaveValue("Goose");
    expect(within(drawer).getByLabelText("Harness ID")).toHaveValue("goose");
    expect(within(drawer).getByLabelText("Harness command")).toHaveValue("goose");
    expect(within(drawer).getByLabelText("Harness arguments")).toHaveValue("acp");
    expect(within(drawer).getByLabelText("Harness state folders")).toHaveValue(".config/goose");

    await user.click(within(drawer).getByRole("button", { name: "Save harness" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Add coding harness" })).toBeNull();
    });

    const gooseRadio = await within(section).findByRole("radio", {
      name: "Use Goose as default",
    });
    await user.click(gooseRadio);
    await waitFor(() => {
      expect(gooseRadio).toHaveAttribute("aria-checked", "true");
    });

    const removeButton = within(section).getByRole("button", { name: "Remove Goose" });
    await user.click(removeButton);
    const confirmDialog = await screen.findByRole("dialog", { name: "Remove Goose?" });
    await user.click(within(confirmDialog).getByRole("button", { name: "Remove harness" }));

    await waitFor(() => {
      expect(
        within(section).getByRole("radio", { name: "Use Atlas's coding agent as default" }),
      ).toHaveAttribute("aria-checked", "true");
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
