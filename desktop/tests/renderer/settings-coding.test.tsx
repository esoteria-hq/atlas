// Settings > Coding (coding_harness.read, set_default, save, remove): view Pi and Atlas's
// built-in harnesses, browse the open-source ACP catalog, add/edit/remove harnesses, and pick the
// default run location.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo } from "./open-main-window";

describe("Settings > Coding", () => {
  it("shows Pi as default and lists the 7-agent open-source ACP catalog and which are here already", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "Coding");

    const defaultGroup = await within(section).findByRole("radiogroup", {
      name: "Default coding agent",
    });
    const piRadio = within(defaultGroup).getByRole("radio", { name: "Use Pi as default" });
    expect(piRadio).toHaveAttribute("aria-checked", "true");
    expect(
      within(defaultGroup).getByRole("radio", { name: "Use Atlas's coding agent as default" }),
    ).toHaveAttribute("aria-checked", "false");
    expect(within(defaultGroup).getAllByText("Ready")).toHaveLength(2);

    const catalog = within(section).getByRole("region", { name: "More coding agents" });
    for (const name of [
      "OpenCode",
      "OpenHands",
      "Qwen Code",
      "Hermes",
      "Kimi CLI",
      "Goose",
      "Cline",
    ]) {
      expect(within(catalog).getByText(name)).toBeInTheDocument();
    }
    expect(within(catalog).getAllByText("Already on this computer")).toHaveLength(2);
    // How to install one waits until it is added: no command stands in the list.
    expect(within(catalog).queryByText(/brew install|npm install/)).toBeNull();
  });

  it("adds OpenHands in one click, sets it as default, edits its model, and removes it", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "Coding");

    await user.click(await within(section).findByRole("button", { name: "Add OpenHands" }));

    const defaultGroup = within(section).getByRole("radiogroup", {
      name: "Default coding agent",
    });
    const openHandsRadio = await within(defaultGroup).findByRole("radio", {
      name: "Use OpenHands as default",
    });
    const catalog = within(section).getByRole("region", { name: "More coding agents" });
    expect(within(catalog).queryByRole("button", { name: "Add OpenHands" })).toBeNull();

    await user.click(openHandsRadio);
    await waitFor(() => {
      expect(openHandsRadio).toHaveAttribute("aria-checked", "true");
    });

    await user.click(within(section).getByRole("button", { name: "Edit OpenHands" }));
    const editDrawer = await screen.findByRole("dialog", { name: "Edit OpenHands" });
    const modelInput = within(editDrawer).getByLabelText("Agent default model");
    await user.type(modelInput, "claude-sonnet-4-5");
    await user.click(within(editDrawer).getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Edit OpenHands" })).toBeNull();
    });
    expect(within(defaultGroup).getByText("claude-sonnet-4-5")).toBeInTheDocument();

    await user.click(within(section).getByRole("button", { name: "Remove OpenHands" }));
    const confirmDialog = await screen.findByRole("dialog", { name: "Remove OpenHands?" });
    await user.click(within(confirmDialog).getByRole("button", { name: "Remove" }));

    await waitFor(() => {
      expect(
        within(defaultGroup).getByRole("radio", { name: "Use Pi as default" }),
      ).toHaveAttribute("aria-checked", "true");
    });
    expect(within(section).getByRole("button", { name: "Add OpenHands" })).toBeInTheDocument();
  });

  it("supports adding Goose from a start in its window", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "Coding");

    await user.click(await within(section).findByRole("button", { name: "Add a coding agent" }));
    const drawer = await screen.findByRole("dialog", { name: "Add a coding agent" });
    await user.click(within(drawer).getByRole("button", { name: "Goose" }));
    expect(within(drawer).getByLabelText("Agent name")).toHaveValue("Goose");
    expect(within(drawer).getByLabelText("Agent ID")).toHaveValue("goose");
    expect(within(drawer).getByLabelText("Agent command")).toHaveValue("goose");
    expect(within(drawer).getByLabelText("Agent arguments")).toHaveValue("acp");
    expect(within(drawer).getByLabelText("Agent state folders")).toHaveValue(".config/goose");

    await user.click(within(drawer).getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Add a coding agent" })).toBeNull();
    });

    const defaultGroup = within(section).getByRole("radiogroup", {
      name: "Default coding agent",
    });
    expect(
      await within(defaultGroup).findByRole("radio", { name: "Use Goose as default" }),
    ).toBeInTheDocument();
    expect(within(defaultGroup).getByText("Not found")).toBeInTheDocument();
    const gooseHint = within(defaultGroup).getByText("brew install block-goose-cli");
    expect(gooseHint).toBeInTheDocument();
    expect(gooseHint.closest("button")).toBeNull();

    await user.click(within(section).getByRole("button", { name: "Customize Cline" }));
    const customizeDrawer = await screen.findByRole("dialog", { name: "Add a coding agent" });
    expect(within(customizeDrawer).getByLabelText("Agent name")).toHaveValue("Cline");
    expect(within(customizeDrawer).getByLabelText("Agent command")).toHaveValue("cline");
    expect(within(customizeDrawer).getByLabelText("Agent arguments")).toHaveValue("--acp");
    await user.click(within(customizeDrawer).getByRole("button", { name: "Cancel" }));
  });

  it("shows Local | Cloud segmented control when a cloud computer is configured", async () => {
    const engine = new FakeEngine();
    engine.codingHarnesses.hasCloudComputer = true;
    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "Coding");

    const placeGroup = await within(section).findByRole("radiogroup", {
      name: "Default run location",
    });
    const localRadio = within(placeGroup).getByRole("radio", { name: "Local" });
    const cloudRadio = within(placeGroup).getByRole("radio", { name: "Cloud" });
    expect(localRadio).toHaveAttribute("aria-checked", "true");
    expect(cloudRadio).toHaveAttribute("aria-checked", "false");

    await user.click(cloudRadio);
    await waitFor(() => {
      expect(cloudRadio).toHaveAttribute("aria-checked", "true");
    });
    expect(engine.codingHarnesses.defaultPlace).toBe("cloud_computer");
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

  it("auto-slugifies the ID while typing Name until the user edits ID manually", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
    const section = await settingsTo(user, "Coding");

    await user.click(await within(section).findByRole("button", { name: "Add a coding agent" }));
    const drawer = await screen.findByRole("dialog", { name: "Add a coding agent" });
    const nameInput = within(drawer).getByLabelText("Agent name");
    const idInput = within(drawer).getByLabelText("Agent ID");

    await user.type(nameInput, "My Agent");
    expect(idInput).toHaveValue("my-agent");

    await user.clear(idInput);
    await user.type(idInput, "custom-slug");
    await user.type(nameInput, " Pro");
    expect(idInput).toHaveValue("custom-slug");
  });
});
