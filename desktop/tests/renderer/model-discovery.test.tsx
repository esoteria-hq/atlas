// Model capability discovery across Chat (ModelSetupCard), Make (MakeModelStrip), Settings › Models
// (tab status dots), and Home (HomeModelNudge for background & decision models).
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ModelSetupCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMake } from "./make-world";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

function imageCard(sessionId: string, overrides: Partial<ModelSetupCard> = {}): ModelSetupCard {
  return {
    id: "model-card-1",
    session_id: sessionId,
    tool_call_id: "call-img-1",
    capability: "image",
    name: "Image model",
    why: "to generate your picture",
    state: "waiting",
    asked_at: 1000,
    configured_label: "",
    reusable_provider: null,
    providers: [
      {
        id: "openai",
        name: "OpenAI",
        model: "gpt-image-2",
        keys_at: "https://platform.openai.com/api-keys",
        key_from: null,
      },
      {
        id: "gemini",
        name: "Google",
        model: "gemini-3.1-flash-image-preview",
        keys_at: "https://aistudio.google.com/apikey",
        key_from: null,
      },
    ],
    ...overrides,
  };
}

it("shows ModelSetupCard inline under Atlas's reply and saves a pasted key", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Make me a launch illustration{Enter}");
  const run = await engine.nextRun();
  const card = imageCard(run.sessionId);

  await engineDoes(() => {
    run.toolStart("call-img-1", "GenerateImage", { description: "launch" });
    run.toolComplete("call-img-1", "GenerateImage", true, "Setup card shown.");
    engine.modelSetupCards.ask(card);
    run.complete("Connect an image model to make that picture.");
  });

  const region = await screen.findByRole("region", { name: "Image model" });
  await opened.user.click(await within(region).findByRole("button", { name: "Paste a key" }));
  await opened.user.type(
    within(region).getByLabelText("OpenAI API key"),
    "sk-test-image-key-123456",
  );
  await opened.user.click(within(region).getByRole("button", { name: "Save & continue" }));

  await waitFor(() =>
    expect(screen.getByRole("region", { name: "Image model ready" })).toBeVisible(),
  );
  expect(screen.getByText("OpenAI · gpt-image-2")).toBeVisible();
});

it("offers 1-click reuse on ModelSetupCard when a compatible provider key is already saved", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Draw a lighthouse{Enter}");
  const run = await engine.nextRun();
  const reusable = {
    id: "gemini",
    name: "Google",
    model: "gemini-3.1-flash-image-preview",
    keys_at: "https://aistudio.google.com/apikey",
    key_from: "environment" as const,
  };
  const card = imageCard(run.sessionId, { reusable_provider: reusable });

  await engineDoes(() => {
    run.toolStart("call-img-1", "GenerateImage", { description: "lighthouse" });
    run.toolComplete("call-img-1", "GenerateImage", true, "Setup card shown.");
    engine.modelSetupCards.ask(card);
    run.complete("Your Google key can generate pictures.");
  });

  const region = await screen.findByRole("region", { name: "Image model" });
  await opened.user.click(within(region).getByRole("button", { name: "Use Google" }));

  await waitFor(() =>
    expect(screen.getByRole("region", { name: "Image model ready" })).toBeVisible(),
  );
  expect(engine.paramsSent("model_setup_card.save_key").at(-1)).toMatchObject({
    card_id: card.id,
    provider: "gemini",
    key: null,
  });
});

it("shows the pre-submit setup strip in Make only when Picture is selected without an image model", async () => {
  const engine = new FakeEngine();
  engine.image.chosen = null;
  const { user } = await openMake(engine);

  expect(screen.queryByRole("region", { name: "Image model setup" })).toBeNull();

  await user.click(screen.getByRole("button", { name: /What to make:/ }));
  const pictureItem = await screen.findByRole("menuitemradio", { name: "Picture" });
  expect(pictureItem).toHaveAttribute("data-needs-setup", "");
  await user.click(pictureItem);

  const strip = await screen.findByRole("region", { name: "Image model setup" });
  expect(within(strip).getByText("No image model connected")).toBeVisible();
  expect(within(strip).getByRole("button", { name: "Connect OpenRouter" })).toBeVisible();
  expect(within(strip).getByRole("button", { name: "Other image models" })).toBeVisible();
});

it.each([
  ["draws", /Atlas draws pictures itself, in code/, "Atlas draws pictures itself, in code"],
  ["onPlan", /Your ChatGPT plan makes the pictures/, "Your ChatGPT plan makes the pictures"],
] as const)(
  "asks for no image model in Make where pictures are made without one (%s), and says where to add one",
  async (how, line, active) => {
    const engine = new FakeEngine();
    engine.image.chosen = null;
    engine.image[how] = true;
    const { user } = await openMake(engine);

    await user.click(screen.getByRole("button", { name: /What to make:/ }));
    const pictureItem = await screen.findByRole("menuitemradio", { name: "Picture" });
    expect(pictureItem).not.toHaveAttribute("data-needs-setup");
    await user.click(pictureItem);

    expect(await screen.findByText(line)).toBeVisible();
    expect(screen.queryByRole("region", { name: "Image model setup" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "an image model" }));
    expect(await screen.findByText("Active image model")).toBeVisible();
    expect(screen.getByText(active)).toBeVisible();
  },
);

it("opens Settings › Models directly on the category tabs without a capabilities overview card", async () => {
  const engine = new FakeEngine();
  engine.image.chosen = null;
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Settings");
  await user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Models",
    }),
  );

  const tabs = await screen.findByRole("radiogroup", { name: "Model category" });
  expect(within(tabs).getByRole("radio", { name: "Language" })).toBeVisible();
  expect(within(tabs).getByRole("radio", { name: "Image" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Model capabilities overview" })).toBeNull();
});

it("shows the background model nudge on Home when routines run on a subscription and hides after Not now", async () => {
  const engine = new FakeEngine();
  engine.connect("vivek@example.com");
  engine.discovery = { ...engine.discovery, state: "ready" };
  engine.modelKey.view = {
    ...engine.modelKey.view,
    use: "claude-subscription",
    subscription: {
      name: "claude",
      since: 1000,
      sign_in: "program",
      in_config: false,
      note: null,
      model: "claude-sonnet",
    },
    background: { mode: "inherit", effort: "medium" },
  };
  for (const [id, name] of [
    ["r-1", "Morning brief"],
    ["r-2", "Weekly review"],
  ] as const) {
    engine.routines.set(id, {
      id,
      name,
      enabled: true,
      description: name,
      kind: "scheduled",
      trigger: { kind: "cron", expression: "0 8 * * *" },
      automation: "ask",
      instruction: "Brief me",
      last_run: null,
      next_run: null,
      area: null,
      memory: [],
      runs: [],
      stuck: null,
      end: null,
    } as never);
  }

  const { user } = await openMainWindow({ engine });
  const nudge = await screen.findByRole("region", {
    name: "Routines are using your Claude plan",
  });
  expect(nudge).toBeVisible();

  await user.click(within(nudge).getByRole("button", { name: "Not now" }));
  await waitFor(() =>
    expect(
      screen.queryByRole("region", { name: "Routines are using your Claude plan" }),
    ).toBeNull(),
  );
});

it("shows the decision model nudge on Home once ambient filtering runs on the main model", async () => {
  const engine = new FakeEngine();
  engine.connect("vivek@example.com");
  engine.discovery = { ...engine.discovery, state: "ready" };
  engine.bringing.page = {
    ...engine.bringing.page,
    decision: {
      provider: "auto",
      effective: "llm",
      typesafe_configured: false,
      llm_checks: 8,
    },
  };

  await openMainWindow({ engine });
  expect(
    await screen.findByRole("region", {
      name: "Event filter is running on your main model",
    }),
  ).toBeVisible();
});
