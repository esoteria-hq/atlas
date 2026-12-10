// Settings › Models › Language › Subagents: subscription subagent models with validation,
// zero-friction same-provider key reuse, separate API provider/local server, effort, and reset.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const CLAUDE_KEY = "sk-ant-api03-the-users-own-key";
const DEEPSEEK_KEY = "sk-deepseek-the-users-subagent-key";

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

describe("Settings › Models › Language › Subagents", () => {
  it("shows Same as active model by default under Subagents", async () => {
    const { section } = await openModels();
    const subagents = within(await section.findByRole("region", { name: "Subagents" }));

    expect(subagents.getByText("Same as active model")).toBeVisible();
    expect(
      subagents.getByText("Use a faster or cheaper model for background helpers"),
    ).toBeVisible();
    expect(subagents.getByRole("button", { name: "Customize" })).toBeVisible();
  });

  it("configures a Claude subscription subagent without a key, rejects non-Claude custom IDs, and allows switching to an API provider", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(DEEPSEEK_KEY);
    const { user, section } = await openModels(engine);

    const subs = within(await section.findByRole("region", { name: "Subscriptions" }));
    await user.click(subs.getByRole("button", { name: /Claude/ }));
    await user.click(subs.getByRole("button", { name: "Connect" }));
    expect(await section.findByText("Claude subscription")).toBeVisible();

    const subagents = within(section.getByRole("region", { name: "Subagents" }));
    await user.click(subagents.getByRole("button", { name: "Customize" }));

    const form = within(subagents.getByRole("form", { name: "Subagent model" }));
    expect(
      form.getByText("Uses your active Claude subscription (Claude models only)."),
    ).toBeVisible();
    expect(form.getByRole("combobox", { name: "Model" })).toHaveValue("claude-haiku-5-5");
    expect(form.queryByLabelText(/key/i)).not.toBeInTheDocument();

    const effort = within(form.getByRole("radiogroup", { name: "Subagent reasoning effort" }));
    expect(effort.getByRole("radio", { name: "Low" })).toHaveAttribute("aria-checked", "true");

    await user.click(form.getByRole("button", { name: "Save subagent model" }));
    expect(await subagents.findByText("Claude subscription · claude-haiku-5-5")).toBeVisible();
    expect(subagents.getByText("Subagents · Low effort")).toBeVisible();
    expect(engine.modelKey.view.subagent).toMatchObject({
      mode: "subscription",
      subscription: "claude",
      model: "claude-haiku-5-5",
      effort: "low",
    });

    await user.click(subagents.getByRole("button", { name: "Edit" }));
    const editForm = within(subagents.getByRole("form", { name: "Subagent model" }));
    await user.selectOptions(editForm.getByRole("combobox", { name: "Model" }), "__custom__");
    await user.type(editForm.getByLabelText("Custom model ID"), "gpt-5.6-luna");
    await user.click(editForm.getByRole("button", { name: "Save subagent model" }));

    expect(await editForm.findByRole("alert")).toHaveTextContent(/only runs Claude models/i);

    const source = within(editForm.getByRole("radiogroup", { name: "Subagent source" }));
    await user.click(source.getByRole("radio", { name: "API provider or local" }));
    await user.selectOptions(editForm.getByLabelText("Subagent provider"), "deepseek");
    await user.type(editForm.getByLabelText("Subagent DeepSeek key"), DEEPSEEK_KEY);
    await user.click(
      within(editForm.getByRole("radiogroup", { name: "Subagent reasoning effort" })).getByRole(
        "radio",
        { name: "Medium" },
      ),
    );
    await user.click(editForm.getByRole("button", { name: "Save subagent model" }));

    expect(await subagents.findByText("DeepSeek · deepseek-flash")).toBeVisible();
    expect(subagents.getByText("Subagents · Medium effort")).toBeVisible();
    expect(engine.modelKey.view.subagent).toMatchObject({
      mode: "provider",
      provider: "deepseek",
      model: "deepseek-flash",
      effort: "medium",
    });
  });

  it("configures a ChatGPT subscription subagent without a key, rejects Claude custom IDs, and clears when leaving the subscription", async () => {
    const engine = new FakeEngine();
    const { user, section } = await openModels(engine);

    const subs = within(await section.findByRole("region", { name: "Subscriptions" }));
    await user.click(subs.getByRole("button", { name: /ChatGPT/ }));
    await user.click(subs.getByRole("button", { name: "Connect" }));
    expect(await section.findByText("ChatGPT subscription")).toBeVisible();

    const subagents = within(section.getByRole("region", { name: "Subagents" }));
    await user.click(subagents.getByRole("button", { name: "Customize" }));

    const form = within(subagents.getByRole("form", { name: "Subagent model" }));
    expect(
      form.getByText("Uses your active ChatGPT subscription (ChatGPT and Codex models only)."),
    ).toBeVisible();
    expect(form.getByRole("combobox", { name: "Model" })).toHaveValue("gpt-5.6-luna");
    expect(form.queryByLabelText(/key/i)).not.toBeInTheDocument();

    await user.click(form.getByRole("button", { name: "Save subagent model" }));
    expect(await subagents.findByText("ChatGPT subscription · gpt-5.6-luna")).toBeVisible();
    expect(subagents.getByText("Subagents · Low effort")).toBeVisible();

    await user.click(subagents.getByRole("button", { name: "Edit" }));
    const editForm = within(subagents.getByRole("form", { name: "Subagent model" }));
    await user.selectOptions(editForm.getByRole("combobox", { name: "Model" }), "__custom__");
    await user.type(editForm.getByLabelText("Custom model ID"), "claude-haiku-5-5");
    await user.click(editForm.getByRole("button", { name: "Save subagent model" }));

    expect(await editForm.findByRole("alert")).toHaveTextContent(
      /only runs ChatGPT and Codex models/i,
    );

    await user.click(subagents.getByRole("button", { name: "Close" }));
    await user.click(section.getByRole("button", { name: "Disconnect" }));
    expect(await subagents.findByText("Same as active model")).toBeVisible();
  });

  it("reuses the primary API key on the same provider without re-pasting, switches to another provider, and resets", async () => {
    const engine = new FakeEngine();
    engine.modelKey.takes.add(CLAUDE_KEY);
    engine.modelKey.takes.add(DEEPSEEK_KEY);
    const { user, section } = await openModels(engine);

    const providers = within(await section.findByRole("region", { name: "API providers & local" }));
    await user.click(providers.getByRole("button", { name: /Anthropic/ }));
    await user.type(providers.getByLabelText("Anthropic key"), CLAUDE_KEY);
    await user.selectOptions(providers.getByLabelText("Anthropic model"), "claude-opus-5-5");
    await user.click(providers.getByRole("button", { name: "Connect" }));
    expect(await section.findByText("Anthropic · claude-opus-5-5")).toBeVisible();

    const subagents = within(section.getByRole("region", { name: "Subagents" }));
    await user.click(subagents.getByRole("button", { name: "Customize" }));

    const form = within(subagents.getByRole("form", { name: "Subagent model" }));
    expect(form.queryByRole("radiogroup", { name: "Subagent source" })).not.toBeInTheDocument();
    expect(form.getByLabelText("Subagent provider")).toHaveValue("anthropic");
    expect(form.getByLabelText("Subagent Anthropic key")).toHaveAttribute(
      "placeholder",
      "Uses your saved key (paste to override)",
    );

    await user.selectOptions(form.getByRole("combobox", { name: "Model" }), "claude-haiku-5-5");
    const saveButton = form.getByRole("button", { name: "Save subagent model" });
    expect(saveButton).toBeEnabled();
    await user.click(saveButton);

    expect(await subagents.findByText("Anthropic · claude-haiku-5-5")).toBeVisible();
    expect(subagents.getByText("Subagents · Low effort")).toBeVisible();
    expect(engine.modelKey.subagentSaved).toBe(CLAUDE_KEY);

    await user.click(subagents.getByRole("button", { name: "Edit" }));
    const editForm = within(subagents.getByRole("form", { name: "Subagent model" }));
    expect(editForm.getByLabelText("Subagent Anthropic key")).toHaveAttribute(
      "placeholder",
      "Leave empty to keep saved key",
    );

    await user.selectOptions(editForm.getByLabelText("Subagent provider"), "deepseek");
    expect(editForm.getByRole("button", { name: "Save subagent model" })).toBeDisabled();
    await user.type(editForm.getByLabelText("Subagent DeepSeek key"), DEEPSEEK_KEY);
    await user.click(editForm.getByRole("button", { name: "Save subagent model" }));

    expect(await subagents.findByText("DeepSeek · deepseek-flash")).toBeVisible();
    expect(engine.modelKey.subagentSaved).toBe(DEEPSEEK_KEY);

    await user.click(subagents.getByRole("button", { name: "Reset" }));
    expect(await subagents.findByText("Same as active model")).toBeVisible();
    expect(engine.modelKey.view.subagent).toEqual({ mode: "inherit" });
  });

  it("supports a local model server with detected quick-pick and renders server notes", async () => {
    const engine = new FakeEngine();
    engine.modelKey.servers.set("http://127.0.0.1:11434", ["qwen3:8b"]);
    engine.modelKey.serverNotes = [
      "qwen3:8b can't see images. Browser subagents stay on your main vision model.",
    ];
    engine.modelKey.localServers = [
      {
        name: "Ollama",
        address: "http://127.0.0.1:11434",
        models: ["qwen3:8b"],
        needs_key: false,
      },
    ];
    const { user, section } = await openModels(engine);

    const subagents = within(await section.findByRole("region", { name: "Subagents" }));
    await user.click(subagents.getByRole("button", { name: "Customize" }));

    const form = within(subagents.getByRole("form", { name: "Subagent model" }));
    await user.selectOptions(form.getByLabelText("Subagent provider"), "My own model");
    await user.click(await form.findByRole("button", { name: "Use Ollama (1)" }));
    await user.click(form.getByRole("button", { name: "Save subagent model" }));

    expect(await subagents.findByText("Your model server · qwen3:8b")).toBeVisible();
    expect(subagents.getByText("Subagents · Low effort · http://127.0.0.1:11434")).toBeVisible();
    expect(
      subagents.getByText(
        "qwen3:8b can't see images. Browser subagents stay on your main vision model.",
      ),
    ).toBeVisible();
  });
});
