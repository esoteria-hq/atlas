// Settings › Model: auto-detected local Ollama/LM Studio servers, saving a companion API key
// beside an active subscription, and configuring a dedicated Background work model.
import { within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { CLAUDE_KEY, openModel } from "./settings-model-page";

describe("Settings › Model — mixed models and local servers", () => {
  it("offers one-click fill for detected local Ollama servers", async () => {
    const engine = new FakeEngine();
    engine.modelKey.localServers = [
      {
        name: "Ollama",
        address: "http://127.0.0.1:11434",
        models: ["qwen3:8b"],
        needs_key: false,
      },
    ];
    engine.modelKey.servers.set("http://127.0.0.1:11434", ["qwen3:8b"]);
    const { user, section } = await openModel(engine);
    const form = within(await section.findByRole("form", { name: "Your own key" }));
    await user.selectOptions(form.getByRole("combobox", { name: "Provider" }), "My own model");

    await user.click(await form.findByRole("button", { name: "Use Ollama (1)" }));
    expect(form.getByRole("textbox", { name: "Address" })).toHaveValue("http://127.0.0.1:11434");
    await user.click(form.getByRole("button", { name: "Save" }));
    expect(await section.findByText(/qwen3:8b at http:\/\/127\.0\.0\.1:11434/)).toBeInTheDocument();
  });

  it("keeps an active subscription when saving a companion key and configures a background model", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    engine.modelKey.servers.set("http://127.0.0.1:11434", ["qwen3:8b"]);
    engine.modelKey.localServers = [
      {
        name: "Ollama",
        address: "http://127.0.0.1:11434",
        models: ["qwen3:8b"],
        needs_key: false,
      },
    ];
    const { user, section } = await openModel(engine);
    const claude = within(await section.findByRole("form", { name: "Your Claude subscription" }));
    await user.click(claude.getByRole("button", { name: "Use it" }));
    await section.findByText("Your Claude subscription");

    const own = within(section.getByRole("form", { name: "Your own key" }));
    await user.selectOptions(own.getByRole("combobox", { name: "Provider" }), "Anthropic");
    await user.type(own.getByLabelText("Anthropic key"), CLAUDE_KEY);
    await user.click(own.getByRole("button", { name: "Keep subscription & save" }));

    expect(await section.findByText("Your Claude subscription")).toBeInTheDocument();
    expect(
      section.getByText(/Looking at pictures, coding jobs and reruns run on your Anthropic key/),
    ).toBeInTheDocument();

    const bgRegion = within(section.getByRole("region", { name: "Background work" }));
    await user.click(bgRegion.getByRole("button", { name: "Choose model" }));
    const bgForm = within(bgRegion.getByRole("form", { name: "Background work model" }));
    await user.selectOptions(
      bgForm.getByRole("combobox", { name: "Background provider" }),
      "My own model",
    );
    await user.click(await bgForm.findByRole("button", { name: "Use Ollama (1)" }));
    await user.click(bgForm.getByRole("button", { name: "Save background model" }));
    expect(await bgRegion.findByText("Your model server · qwen3:8b")).toBeInTheDocument();

    await user.click(bgRegion.getByRole("button", { name: "Remove" }));
    expect(await bgRegion.findByText("Same as your main model")).toBeInTheDocument();
  });
});
