// The composer's model and reasoning effort picker and its `+` menu.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  ModelKeyProgramsView,
  ModelKeyView,
  SubscriptionProgramView,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { ComposerModelPicker, ComposerPlusMenu } from "../../src/renderer/components/composer";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
import type { EngineClient } from "../../src/shared/engine-client";

type Sent = { method: string; params: unknown };
type Answer = unknown | ((params: unknown) => unknown);

function stubEngine(answers: Record<string, Answer>) {
  const sent: Sent[] = [];
  const answer = async (method: string, params: unknown) => {
    sent.push({ method, params });
    const given = answers[method];
    return typeof given === "function" ? (given as (params: unknown) => unknown)(params) : given;
  };
  const engine = {
    request: answer,
    once: answer,
    onEvent: () => () => undefined,
  };
  return { engine: engine as unknown as EngineClient, sent };
}

function stubBridge() {
  Reflect.set(window, "atlas", {
    connection: async () => ({ serverUrl: "http://engine.test", token: "secret-token" }),
  });
}

function mount(ui: ReactNode, engine: EngineClient) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const navigator = createNavigator();
  const rendered = render(
    <QueryClientProvider client={queries}>
      <EngineContext value={engine}>
        <NavigatorContext value={navigator}>{ui}</NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  return { ...rendered, navigator, queries, user: userEvent.setup() };
}

afterEach(() => {
  Reflect.deleteProperty(window, "atlas");
});

function programOf(choices: { name: string; shown: string }[]): SubscriptionProgramView {
  return {
    state: "signed-in",
    account: null,
    atlas: null,
    install: "",
    sign_in: "",
    models: choices.map((choice) => choice.name),
    model_choices: choices.map((choice, index) => ({
      ...choice,
      recommended: index === 0,
      efforts: null,
    })),
    models_listed: true,
  };
}

function modelKeyOf(overrides: Partial<ModelKeyView>): ModelKeyView {
  return {
    use: "own-key",
    plan: "own-key",
    provider: null,
    model: null,
    saved_at: null,
    refused: null,
    address: null,
    notes: [],
    providers: [],
    subscription: null,
    effort: "high",
    recipients: [],
    ...overrides,
  };
}

describe("ComposerModelPicker", () => {
  it("switches a ChatGPT plan's model and the reasoning effort", async () => {
    stubBridge();
    let view = modelKeyOf({
      use: "chatgpt-subscription",
      subscription: {
        name: "chatgpt",
        since: 1,
        sign_in: "program",
        in_config: false,
        note: null,
        model: "gpt-a",
      },
    });
    const programs: ModelKeyProgramsView = {
      claude: programOf([]),
      chatgpt: programOf([
        { name: "gpt-a", shown: "GPT A" },
        { name: "gpt-b", shown: "GPT B" },
      ]),
    };
    const { engine, sent } = stubEngine({
      "model_key.get": () => view,
      "model_key.programs": programs,
      "model_key.set_effort": (params: unknown) => {
        view = { ...view, ...(params as Pick<ModelKeyView, "effort">) };
        return view;
      },
      "model_key.use_subscription": () => view,
    });
    const { user, navigator } = mount(<ComposerModelPicker />, engine);

    const trigger = await screen.findByRole("button", { name: "Model and reasoning effort" });
    await waitFor(() => expect(trigger).toHaveTextContent("GPT A"));
    expect(trigger).toHaveTextContent("High");

    await user.click(trigger);
    const efforts = await screen.findByRole("radiogroup", { name: "Reasoning effort" });
    expect(
      within(efforts)
        .getAllByRole("radio")
        .map((radio) => radio.textContent),
    ).toEqual(["Low", "Medium", "High", "Max"]);
    expect(within(efforts).getByRole("radio", { name: "High" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await user.click(within(efforts).getByRole("radio", { name: "Low" }));
    await waitFor(() =>
      expect(sent).toContainEqual({ method: "model_key.set_effort", params: { effort: "low" } }),
    );
    await waitFor(() => expect(trigger).toHaveTextContent("Low"));

    const models = screen.getByRole("radiogroup", { name: "Model" });
    expect(within(models).getByRole("radio", { name: "GPT A" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await user.click(within(models).getByRole("radio", { name: "GPT B" }));
    await waitFor(() =>
      expect(sent).toContainEqual({
        method: "model_key.use_subscription",
        params: { name: "chatgpt", model: "gpt-b" },
      }),
    );

    await user.click(screen.getByRole("button", { name: "Model settings →" }));
    expect(navigator.$nav.get()).toMatchObject({ section: "settings", tab: "model" });
  });

  it("switches an own key's model among its provider's models, keeping the saved key", async () => {
    stubBridge();
    const view = modelKeyOf({
      use: "own-key",
      provider: "openai",
      model: "gpt-x",
      providers: [
        {
          name: "openai",
          shown: "OpenAI",
          models: ["gpt-x", "gpt-y"],
          keys_page: null,
          free_tier: null,
        },
      ],
    });
    const { engine, sent } = stubEngine({
      "model_key.get": view,
      "model_key.models": { models: [], listed: false },
      "model_key.save": view,
    });
    const { user } = mount(<ComposerModelPicker />, engine);
    await user.click(await screen.findByRole("button", { name: "Model and reasoning effort" }));
    const models = await screen.findByRole("radiogroup", { name: "Model" });
    await user.click(within(models).getByRole("radio", { name: "gpt-y" }));
    await waitFor(() =>
      expect(sent).toContainEqual({
        method: "model_key.save",
        params: { provider: "openai", model: "gpt-y", key: null },
      }),
    );
    expect(sent.some((each) => each.method === "model_key.programs")).toBe(false);
  });

  it("loads the full live provider model catalog on open, filters it, and switches models", async () => {
    stubBridge();
    const view = modelKeyOf({
      use: "own-key",
      provider: "openai",
      model: "gpt-5.4-mini",
      providers: [
        {
          name: "openai",
          shown: "OpenAI",
          models: ["gpt-5.4", "gpt-5.4-mini"],
          keys_page: null,
          free_tier: null,
        },
      ],
    });
    const liveCatalog = [
      "gpt-5.4",
      "gpt-5.4-mini",
      "gpt-5.4-nano",
      "o3",
      "o4-mini",
      "gpt-4.1",
      "gpt-4.1-mini",
      "gpt-4.1-nano",
    ].map((name, index) => ({ name, shown: name, recommended: index < 2, efforts: null }));
    const { engine, sent } = stubEngine({
      "model_key.get": view,
      "model_key.models": { models: liveCatalog, listed: true },
      "model_key.save": view,
    });
    const { user } = mount(<ComposerModelPicker />, engine);

    const trigger = await screen.findByRole("button", { name: "Model and reasoning effort" });
    expect(sent.some((each) => each.method === "model_key.models")).toBe(false);

    await user.click(trigger);
    const filter = await screen.findByRole("textbox", { name: "Filter models" });
    const models = screen.getByRole("radiogroup", { name: "Model" });
    expect(within(models).getByRole("radio", { name: "o4-mini" })).toBeInTheDocument();

    await user.type(filter, "o4");
    expect(
      within(models)
        .getAllByRole("radio")
        .map((radio) => radio.textContent),
    ).toEqual(["o4-mini"]);

    await user.click(within(models).getByRole("radio", { name: "o4-mini" }));
    await waitFor(() =>
      expect(sent).toContainEqual({
        method: "model_key.save",
        params: { provider: "openai", model: "o4-mini", key: null },
      }),
    );
  });

  it("shows the subscription's default model rather than a stale own-key model", async () => {
    stubBridge();
    const view = modelKeyOf({
      use: "chatgpt-subscription",
      provider: "openai",
      model: "gpt-5.4-mini",
      subscription: {
        name: "chatgpt",
        since: 1,
        sign_in: "program",
        in_config: false,
        note: null,
        model: null,
      },
    });
    const programs: ModelKeyProgramsView = {
      claude: programOf([]),
      chatgpt: programOf([
        { name: "gpt-6.2-sol", shown: "GPT-6.2 Sol" },
        { name: "gpt-6.3-astra", shown: "GPT-6.3 Astra" },
      ]),
    };
    const { engine } = stubEngine({
      "model_key.get": view,
      "model_key.programs": programs,
    });
    mount(<ComposerModelPicker />, engine);

    const trigger = await screen.findByRole("button", { name: "Model and reasoning effort" });
    await waitFor(() => expect(trigger).toHaveTextContent("GPT-6.2 Sol"));
    expect(trigger).not.toHaveTextContent("gpt-5.4-mini");
  });
});

describe("ComposerPlusMenu", () => {
  it("attaches a file, inserts a skill and mentions a file", async () => {
    stubBridge();
    const onAttachFile = vi.fn();
    const onInsertSkill = vi.fn();
    const onMentionFile = vi.fn();
    const { engine } = stubEngine({});
    const { user } = mount(
      <ComposerPlusMenu
        onAttachFile={onAttachFile}
        onInsertSkill={onInsertSkill}
        onMentionFile={onMentionFile}
      />,
      engine,
    );
    const plus = screen.getByRole("button", { name: "Add attachment or skill" });

    await user.click(plus);
    await user.click(await screen.findByRole("menuitem", { name: "Attach file or image" }));
    expect(onAttachFile).toHaveBeenCalledTimes(1);

    await user.click(plus);
    await user.click(await screen.findByRole("menuitem", { name: /Insert skill/ }));
    expect(onInsertSkill).toHaveBeenCalledTimes(1);

    await user.click(plus);
    await user.click(await screen.findByRole("menuitem", { name: /Mention file/ }));
    expect(onMentionFile).toHaveBeenCalledTimes(1);
  });

  it("leaves out Mention file where the box can't mention files", async () => {
    stubBridge();
    const { engine } = stubEngine({});
    const { user } = mount(
      <ComposerPlusMenu onAttachFile={() => undefined} onInsertSkill={() => undefined} />,
      engine,
    );
    await user.click(screen.getByRole("button", { name: "Add attachment or skill" }));
    await screen.findByRole("menuitem", { name: "Attach file or image" });
    expect(screen.queryByRole("menuitem", { name: /Mention file/ })).toBeNull();
  });
});
