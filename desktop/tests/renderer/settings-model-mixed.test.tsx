// Settings › Models › Language: subscriptions with model choice, API providers with live & custom
// models, local servers, background model, and usage.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const CLAUDE_KEY = "sk-ant-api03-the-users-own-key";
const OPENAI_KEY = "sk-proj-the-users-own-openai-key";

async function openModels(engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, "Settings");
  await page.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Models",
    }),
  );
  const section = within(await screen.findByRole("region", { name: "Models" }));
  return { ...page, engine, section };
}

describe("Settings › Models › Language", () => {
  it("connects Claude and ChatGPT subscriptions with a chosen or custom model", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openModels(engine);
    const subs = await section.findByRole("region", { name: "Subscriptions" });

    await user.click(within(subs).getByRole("button", { name: /Claude/ }));
    await user.selectOptions(within(subs).getByLabelText("Claude model"), "claude-opus-5-5");
    await user.click(within(subs).getByRole("button", { name: "Connect" }));

    expect(await section.findByText("Claude · claude-opus-5-5")).toBeVisible();
    expect(engine.modelKey.view.subscription?.model).toBe("claude-opus-5-5");

    await user.click(within(subs).getByRole("button", { name: /ChatGPT/ }));
    await user.selectOptions(within(subs).getByLabelText("ChatGPT model"), "__custom__");
    await user.type(within(subs).getByLabelText("ChatGPT custom model"), "gpt-5.3-codex");
    await user.click(within(subs).getByRole("button", { name: "Connect" }));

    expect(await section.findByText("ChatGPT · gpt-5.3-codex")).toBeVisible();
    expect(engine.modelKey.view.subscription?.model).toBe("gpt-5.3-codex");
  });

  it("connects an API provider with a key and custom model ID, then switches model without repasting key", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(OPENAI_KEY);
    const { user, section } = await openModels(engine);
    const providers = await section.findByRole("region", { name: "API providers & local" });

    await user.click(within(providers).getByRole("button", { name: /OpenAI/ }));
    await user.type(within(providers).getByLabelText("OpenAI key"), OPENAI_KEY);
    await user.selectOptions(within(providers).getByLabelText("OpenAI model"), "__custom__");
    await user.type(within(providers).getByLabelText("OpenAI custom model"), "gpt-5.4");
    await user.click(within(providers).getByRole("button", { name: "Connect" }));

    expect(await section.findByText("OpenAI · gpt-5.4")).toBeVisible();

    await user.click(within(providers).getByRole("button", { name: /OpenAI/ }));
    await user.selectOptions(within(providers).getByLabelText("OpenAI model"), "gpt-5.6-luna");
    await user.click(within(providers).getByRole("button", { name: "Save" }));

    expect(await section.findByText("OpenAI · gpt-5.6-luna")).toBeVisible();
  });

  it("fills detected local Ollama server in one click and connects", async () => {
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
    const { user, section } = await openModels(engine);
    const providers = await section.findByRole("region", { name: "API providers & local" });

    await user.click(within(providers).getByRole("button", { name: /Local server/ }));
    await user.click(await within(providers).findByRole("button", { name: "Ollama · 1" }));
    expect(within(providers).getByLabelText("Server URL")).toHaveValue("http://127.0.0.1:11434");
    await user.click(within(providers).getByRole("button", { name: "Connect" }));

    expect(await section.findByText("Local server · qwen3:8b")).toBeVisible();
  });

  it("keeps subscription when saving a companion API key and configures a background model", async () => {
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
    const { user, section } = await openModels(engine);
    const subs = await section.findByRole("region", { name: "Subscriptions" });
    await user.click(within(subs).getByRole("button", { name: /Claude/ }));
    await user.click(within(subs).getByRole("button", { name: "Connect" }));
    expect(await section.findByText("Claude subscription")).toBeVisible();

    const providers = section.getByRole("region", { name: "API providers & local" });
    await user.click(within(providers).getByRole("button", { name: /Anthropic/ }));
    await user.type(within(providers).getByLabelText("Anthropic key"), CLAUDE_KEY);
    await user.click(within(providers).getByRole("button", { name: "Keep subscription & save" }));

    expect(await section.findByText("Claude subscription")).toBeVisible();
    expect(engine.modelKey.view.provider).toBe("anthropic");

    const bgRegion = within(section.getByRole("region", { name: "Background tasks" }));
    await user.click(bgRegion.getByRole("button", { name: "Customize" }));
    const bgForm = within(bgRegion.getByRole("form", { name: "Background work model" }));
    await user.click(
      within(bgForm.getByRole("radiogroup", { name: "Background source" })).getByRole("radio", {
        name: "API provider or local",
      }),
    );
    await user.selectOptions(
      bgForm.getByRole("combobox", { name: "Background provider" }),
      "My own model",
    );
    await user.click(await bgForm.findByRole("button", { name: "Use Ollama · 1" }));
    await user.click(bgForm.getByRole("button", { name: "Save background settings" }));
    expect(await bgRegion.findByText("Your model server · qwen3:8b")).toBeInTheDocument();

    await user.click(bgRegion.getByRole("button", { name: "Reset" }));
    expect(await bgRegion.findByText("Same as active model")).toBeInTheDocument();
  });

  it("shows recorded tokens and spend in Usage when non-zero", async () => {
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
    const { section } = await openModels(engine);
    expect(await section.findByText("4,200 in · 1,000 cached · 800 out · $0.1234")).toBeVisible();
  });

  it("routes legacy speech deep-link into Models on the Audio sub-tab", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Where is speech settings?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.complete("Check [Speech](#atlas/settings/speech)."));

    await user.click(within(sessionLog()).getByRole("link", { name: "Speech" }));
    await waitFor(() =>
      expect(screen.getByRole("radio", { name: "Audio" })).toHaveAttribute("aria-checked", "true"),
    );
  });

  it("routes legacy image deep-link into Models on the Image sub-tab", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Where is image settings?{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => run.complete("Check [Image](#atlas/settings/image)."));

    await user.click(within(sessionLog()).getByRole("link", { name: "Image" }));
    await waitFor(() =>
      expect(screen.getByRole("radio", { name: "Image" })).toHaveAttribute("aria-checked", "true"),
    );
  });

  it("supports Claude setup-token, shows provider refusals, and disconnects cleanly", async () => {
    const engine = new FakeEngine();
    engine.modelKey.claude = "signed-out";
    engine.modelKey.takesTokens.add("sk-ant-oat01-a-setup-token-from-claude");
    const { user, section } = await openModels(engine);

    const subs = await section.findByRole("region", { name: "Subscriptions" });
    await user.click(within(subs).getByRole("button", { name: /Claude/ }));
    await user.type(
      within(subs).getByLabelText("Sign-in token"),
      "sk-ant-oat01-a-setup-token-from-claude",
    );
    await user.click(within(subs).getByRole("button", { name: "Connect" }));
    expect(await section.findByText("Claude subscription")).toBeVisible();

    await user.click(section.getByRole("button", { name: "Disconnect" }));
    expect(await section.findByText("Atlas's AI")).toBeVisible();

    const providers = section.getByRole("region", { name: "API providers & local" });
    await user.click(within(providers).getByRole("button", { name: /OpenAI/ }));
    await user.type(within(providers).getByLabelText("OpenAI key"), "sk-refused-key-12345678");
    await user.click(within(providers).getByRole("button", { name: "Connect" }));
    expect(await within(providers).findByRole("alert")).toHaveTextContent(/refused/i);
  });

  it("changes reasoning effort from Settings › Models › Language", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openModels(engine);
    const effort = within(await section.findByRole("radiogroup", { name: "Reasoning effort" }));

    expect(effort.getByRole("radio", { name: "High" })).toHaveAttribute("aria-checked", "true");

    await user.click(effort.getByRole("radio", { name: "Max" }));
    await waitFor(() =>
      expect(effort.getByRole("radio", { name: "Max" })).toHaveAttribute("aria-checked", "true"),
    );
    expect(engine.modelKey.effort).toBe("max");

    await user.click(effort.getByRole("radio", { name: "Low" }));
    await waitFor(() =>
      expect(effort.getByRole("radio", { name: "Low" })).toHaveAttribute("aria-checked", "true"),
    );
    expect(engine.modelKey.effort).toBe("low");
  });

  it("filters long provider model lists like OpenRouter", async () => {
    const engine = new FakeEngine();
    const routerKey = "sk-or-v1-the-users-own-openrouter-key";
    engine.modelKey.takes.add(routerKey);
    engine.modelKey.lists.set("openrouter", {
      listed: true,
      models: [
        ...Array.from({ length: 14 }, (_, i) => ({
          name: `vendor/model-${i}`,
          shown: null,
          recommended: false,
        })),
        { name: "deepseek/deepseek-r1", shown: "DeepSeek R1", recommended: false },
      ],
    });
    const { user, section } = await openModels(engine);
    const providers = await section.findByRole("region", { name: "API providers & local" });

    await user.click(within(providers).getByRole("button", { name: /OpenRouter/ }));
    await user.type(within(providers).getByLabelText("OpenRouter key"), routerKey);

    const filterBox = await within(providers).findByLabelText("Filter OpenRouter models");
    await user.type(filterBox, "deepseek");
    const select = within(providers).getByLabelText("OpenRouter model") as HTMLSelectElement;
    expect(select.value).toBe("deepseek/deepseek-r1");
    await user.click(within(providers).getByRole("button", { name: "Connect" }));

    expect(await section.findByText("OpenRouter · deepseek/deepseek-r1")).toBeVisible();
  });

  it("shows live Codex models with display names, filters them, refreshes new releases, and narrows reasoning effort", async () => {
    const engine = new FakeEngine();
    engine.modelKey.codexChoices = [
      {
        name: "gpt-6.2-sol",
        shown: "GPT-6.2-Sol",
        recommended: true,
        efforts: ["low", "medium", "high", "max"],
      },
      {
        name: "gpt-6.2-astra",
        shown: "GPT-6.2-Astra",
        recommended: false,
        efforts: ["medium", "high"],
      },
      ...Array.from({ length: 5 }, (_, i) => ({
        name: `gpt-6.${i}-extra`,
        shown: `GPT-6.${i} Extra`,
        recommended: false,
        efforts: ["low", "medium", "high"] as ("low" | "medium" | "high")[],
      })),
    ];
    const { user, section } = await openModels(engine);
    const subs = await section.findByRole("region", { name: "Subscriptions" });

    await user.click(within(subs).getByRole("button", { name: /ChatGPT/ }));
    expect(within(subs).getByText(/7 live/)).toBeVisible();
    const select = within(subs).getByLabelText("ChatGPT model") as HTMLSelectElement;
    expect(select.textContent).toContain("GPT-6.2-Sol · recommended");
    expect(select.textContent).toContain("GPT-6.2-Astra");
    expect(select.textContent).toContain("GPT-6.0 Extra (gpt-6.0-extra)");

    const filterBox = within(subs).getByLabelText("Filter ChatGPT models");
    await user.type(filterBox, "Astra");
    expect(select.value).toBe("gpt-6.2-astra");

    engine.modelKey.codexChoices = [
      {
        name: "gpt-6.3-astra",
        shown: "GPT-6.3-Astra",
        recommended: true,
        efforts: ["medium", "high"],
      },
      ...engine.modelKey.codexChoices,
    ];
    await user.click(within(subs).getByRole("button", { name: "Refresh ChatGPT models" }));
    await waitFor(() => expect(engine.modelKey.programsRefreshes).toContain(true));
    await waitFor(() => expect(select.textContent).toContain("GPT-6.3-Astra · recommended"));

    await user.selectOptions(select, "gpt-6.3-astra");
    await user.click(within(subs).getByRole("button", { name: "Connect" }));
    expect(await section.findByText("ChatGPT · gpt-6.3-astra")).toBeVisible();

    const effort = within(section.getByRole("radiogroup", { name: "Reasoning effort" }));
    expect(effort.getByRole("radio", { name: "Medium" })).toBeVisible();
    expect(effort.getByRole("radio", { name: "High" })).toBeVisible();
    expect(effort.queryByRole("radio", { name: "Low" })).not.toBeInTheDocument();
    expect(effort.queryByRole("radio", { name: "Max" })).not.toBeInTheDocument();
  });

  it("loads OpenRouter's public live catalog before any key is pasted and refreshes on demand", async () => {
    const engine = new FakeEngine();
    engine.modelKey.publicLists.set("openrouter", {
      listed: true,
      models: [
        { name: "anthropic/claude-sonnet-5.5", shown: "Claude Sonnet 5.5", recommended: true },
        ...Array.from({ length: 6 }, (_, i) => ({
          name: `vendor/open-model-${i}`,
          shown: `Vendor Model ${i}`,
          recommended: false,
        })),
        { name: "openai/gpt-6.3-astra", shown: "OpenAI GPT-6.3 Astra", recommended: false },
      ],
    });
    const { user, section } = await openModels(engine);
    const providers = await section.findByRole("region", { name: "API providers & local" });

    await user.click(within(providers).getByRole("button", { name: /OpenRouter/ }));
    expect(await within(providers).findByText(/8 live/)).toBeVisible();
    const filterBox = within(providers).getByLabelText("Filter OpenRouter models");
    await user.type(filterBox, "Astra");
    const select = within(providers).getByLabelText("OpenRouter model") as HTMLSelectElement;
    expect(select.value).toBe("openai/gpt-6.3-astra");

    engine.modelKey.publicLists.set("openrouter", {
      listed: true,
      models: [
        { name: "openai/gpt-6.4-astra", shown: "OpenAI GPT-6.4 Astra", recommended: true },
        ...(engine.modelKey.publicLists.get("openrouter")?.models ?? []),
      ],
    });
    await user.click(within(providers).getByRole("button", { name: "Refresh OpenRouter models" }));
    await waitFor(() =>
      expect(
        engine.modelKey.modelsRefreshes.some(
          (call) => call.provider === "openrouter" && call.refresh,
        ),
      ).toBe(true),
    );
    await waitFor(() =>
      expect(select.textContent).toContain("OpenAI GPT-6.4 Astra (openai/gpt-6.4-astra)"),
    );
  });
});
