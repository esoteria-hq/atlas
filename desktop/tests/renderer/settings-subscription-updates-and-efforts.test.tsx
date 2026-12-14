// Settings › Models › Language: native Claude/Codex reasoning effort levels and explicit CLI
// update flow (in-app Update button with auto-refresh, plus Copy command fallback).
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow, railTo } from "./open-main-window";

async function openLanguageModels(engine: FakeEngine, selfHosting?: FakeSelfHosting) {
  const opened = await openMainWindow({
    engine,
    ...(selfHosting ? { bridge: { selfHosting: selfHosting.bridge } } : {}),
  });
  await railTo(opened.user, "Settings");
  await opened.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Models",
    }),
  );
  await screen.findByRole("radiogroup", { name: "Reasoning effort" });
  return opened;
}

it("shows native Codex effort levels (XHigh, Max, Ultra) and sends the chosen level verbatim", async () => {
  const engine = new FakeEngine();
  engine.modelKey.codex = "signed-in";
  engine.modelKey.codexChoices = [
    {
      name: "gpt-6.3-astra",
      shown: "GPT-6.3-Astra",
      recommended: true,
      efforts: ["low", "medium", "high", "xhigh", "max", "ultra"],
    },
  ];
  engine.modelKey.view = {
    ...engine.modelKey.view,
    use: "chatgpt-subscription",
    effort: "high",
    subscription: {
      name: "chatgpt",
      since: 1000,
      sign_in: "program",
      in_config: false,
      note: null,
      model: "gpt-6.3-astra",
    },
  };

  const { user } = await openLanguageModels(engine);
  const effortGroup = await screen.findByRole("radiogroup", { name: "Reasoning effort" });
  await waitFor(() => {
    expect(within(effortGroup).getByRole("radio", { name: "XHigh" })).toBeVisible();
    expect(within(effortGroup).getByRole("radio", { name: "Max" })).toBeVisible();
    expect(within(effortGroup).getByRole("radio", { name: "Ultra" })).toBeVisible();
  });

  await user.click(within(effortGroup).getByRole("radio", { name: "XHigh" }));
  await waitFor(() =>
    expect(engine.paramsSent("model_key.set_effort").at(-1)).toEqual({ effort: "xhigh" }),
  );

  await user.click(within(effortGroup).getByRole("radio", { name: "Ultra" }));
  await waitFor(() =>
    expect(engine.paramsSent("model_key.set_effort").at(-1)).toEqual({ effort: "ultra" }),
  );
});

it("shows native Claude effort levels (XHigh, Max) without collapsing XHigh into Max", async () => {
  const engine = new FakeEngine();
  engine.modelKey.claude = "signed-in";
  engine.modelKey.claudeChoices = [
    {
      name: "claude-fable-5-2",
      shown: "Fable 5.2",
      recommended: true,
      efforts: ["low", "medium", "high", "xhigh", "max"],
    },
  ];
  engine.modelKey.view = {
    ...engine.modelKey.view,
    use: "claude-subscription",
    effort: "high",
    subscription: {
      name: "claude",
      since: 1000,
      sign_in: "program",
      in_config: false,
      note: null,
      model: "claude-fable-5-2",
    },
  };

  const { user } = await openLanguageModels(engine);
  const effortGroup = await screen.findByRole("radiogroup", { name: "Reasoning effort" });
  await waitFor(() => {
    expect(within(effortGroup).getByRole("radio", { name: "XHigh" })).toBeVisible();
    expect(within(effortGroup).getByRole("radio", { name: "Max" })).toBeVisible();
  });
  expect(within(effortGroup).queryByRole("radio", { name: "Ultra" })).toBeNull();

  await user.click(within(effortGroup).getByRole("radio", { name: "XHigh" }));
  await waitFor(() =>
    expect(engine.paramsSent("model_key.set_effort").at(-1)).toEqual({ effort: "xhigh" }),
  );
});

it("updates Codex in-app when running locally and refreshes the model list automatically", async () => {
  const engine = new FakeEngine();
  const selfHosting = new FakeSelfHosting();
  engine.modelKey.codex = "signed-in";
  engine.modelKey.codexVersion = "0.174.0";
  engine.modelKey.codexLatestVersion = "0.177.4";
  engine.modelKey.codexUpdate = "npm install -g @openai/codex@latest";
  engine.modelKey.codexChoices = [
    {
      name: "gpt-6.2-sol",
      shown: "GPT-6.2-Sol",
      recommended: true,
      efforts: ["low", "medium", "high", "xhigh", "max", "ultra"],
    },
  ];
  selfHosting.onPlanUpdate = () => {
    engine.modelKey.codexVersion = "0.177.4";
    engine.modelKey.codexLatestVersion = null;
    engine.modelKey.codexUpdate = null;
    engine.modelKey.codexChoices = [
      {
        name: "gpt-6.3-astra",
        shown: "GPT-6.3-Astra",
        recommended: true,
        efforts: ["low", "medium", "high", "xhigh", "max", "ultra"],
      },
      ...(engine.modelKey.codexChoices ?? []),
    ];
  };

  const { user } = await openLanguageModels(engine, selfHosting);
  await user.click(screen.getByRole("button", { name: /ChatGPT/ }));

  const updateBtn = await screen.findByRole("button", { name: "Update Codex" });
  expect(screen.getByText("Codex 0.177.4 is available")).toBeVisible();

  await user.click(updateBtn);

  await waitFor(() => {
    expect(selfHosting.planUpdates).toEqual(["chatgpt"]);
    expect(engine.modelKey.programsRefreshes.at(-1)).toBe(true);
    expect(screen.queryByText("Codex 0.177.4 is available")).toBeNull();
  });
  const select = screen.getByRole("combobox", { name: "ChatGPT model" });
  expect(within(select).getByRole("option", { name: /GPT-6\.3-Astra/ })).toBeInTheDocument();
});

it("falls back to a copyable command when local update fails", async () => {
  const engine = new FakeEngine();
  const selfHosting = new FakeSelfHosting();
  selfHosting.planUpdateEnds = "failed";
  engine.modelKey.claude = "signed-in";
  engine.modelKey.claudeVersion = "2.1.332";
  engine.modelKey.claudeLatestVersion = "2.1.341";
  engine.modelKey.claudeUpdate = "claude update";

  const { user } = await openLanguageModels(engine, selfHosting);
  const writeText = vi.spyOn(navigator.clipboard, "writeText");
  await user.click(screen.getByRole("button", { name: /Claude/ }));

  await user.click(await screen.findByRole("button", { name: "Update Claude Code" }));

  const copyBtn = await screen.findByRole("button", { name: "Copy command" });
  expect(screen.getByText("claude update")).toBeVisible();
  await user.click(copyBtn);
  await waitFor(() => {
    expect(writeText).toHaveBeenCalledWith("claude update");
    expect(screen.getByRole("button", { name: "Copied" })).toBeVisible();
  });
});

it("shows Copy command directly when Atlas runs without local selfHosting", async () => {
  const engine = new FakeEngine();
  engine.modelKey.codex = "signed-in";
  engine.modelKey.codexVersion = "0.174.0";
  engine.modelKey.codexLatestVersion = "0.177.4";
  engine.modelKey.codexUpdate = "npm install -g @openai/codex@latest";

  const { user } = await openLanguageModels(engine);
  await user.click(screen.getByRole("button", { name: /ChatGPT/ }));

  expect(await screen.findByText("Codex 0.177.4 is available")).toBeVisible();
  expect(screen.getByText("npm install -g @openai/codex@latest")).toBeVisible();
  expect(screen.getByRole("button", { name: "Copy command" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Update Codex" })).toBeNull();
});
