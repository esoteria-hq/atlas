// Settings › Language: auto-detected local Ollama/LM Studio servers, saving a companion API key
// beside an active subscription, configuring a dedicated Background work model, and Usage display.
import { within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { CLAUDE_KEY, openLanguage, pasteKey, sheetOf } from "./settings-language-page";

describe("Settings › Language — mixed models, local servers and usage", () => {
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
    const { user, section } = await openLanguage(engine);
    const sheet = await sheetOf(user, section, "My own model", {
      key: "Set up",
      title: "My own model",
    });

    await user.click(await sheet.findByRole("button", { name: "Use Ollama (1)" }));
    expect(sheet.getByRole("textbox", { name: "Address" })).toHaveValue("http://127.0.0.1:11434");
    await user.click(sheet.getByRole("button", { name: "Save" }));
    const runsOn = within(section.getByRole("region", { name: "Runs on" }));
    expect(await runsOn.findByText(/qwen3:8b at http:\/\/127\.0\.0\.1:11434/)).toBeInTheDocument();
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
    const { user, section } = await openLanguage(engine);
    await user.click(await section.findByRole("button", { name: "Use Claude" }));
    await section.findByText("Your Claude subscription");

    const sheet = await sheetOf(user, section, "Anthropic");
    await pasteKey(user, sheet, "Anthropic key", CLAUDE_KEY);
    await user.click(sheet.getByRole("button", { name: "Keep subscription & save" }));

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

  it("shows recorded tokens and spend in Usage without developer mode", async () => {
    const engine = new FakeEngine();
    engine.handlers["cost.read"] = (_params, { answer }) =>
      answer({
        model_billed_usd: 0.1234,
        paid_tools_estimated_usd: 0,
        computer_estimated_usd: 0,
        reserved_or_uncertain_usd: 0,
        infrastructure_uncertain: true,
        pricing_configured: false,
        storage_month_estimated_usd: null,
        server_month_estimated_usd: null,
        input_tokens: 4200,
        cached_tokens: 1000,
        output_tokens: 800,
        reasoning_tokens: 250,
        research_usage: [],
      });
    const { section } = await openLanguage(engine);
    expect(
      await section.findByText("4,200 in · 1,000 cached · 800 out · 250 reasoning"),
    ).toBeVisible();
    expect(section.getByText("$0.1234")).toBeVisible();
  });
});
