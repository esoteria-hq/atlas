// Settings › Model's model choice (model_key.models, model_key.save): the models the provider
// serves the user's key, newest first, Atlas's recommended one marked, or one typed under Another
// model…; Atlas's suggestions until there is a key. A key typed for one provider never goes to
// another's list, and a refused model can be tried again with the key still typed.
import { act, screen, waitFor, within } from "@testing-library/react";
import type { RpcMethods } from "../../src/contract/generated";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { railTo } from "./open-main-window";
import {
  CLAUDE_KEY,
  OPENAI_KEY,
  offered,
  openModel,
  saves,
  typeModel,
} from "./settings-model-page";

describe("Settings › Model", () => {
  describe("the model choice", () => {
    it("lists the models the provider serves the key, newest first, Atlas's recommended one marked", async () => {
      const engine = new FakeEngine();
      engine.modelKey.takes.add(OPENAI_KEY);
      engine.modelKey.lists.set("openai", {
        models: [
          { name: "gpt-6.2-astra", shown: null, recommended: false },
          { name: "gpt-6-luna", shown: null, recommended: true },
          { name: "gpt-5.6-luna", shown: null, recommended: false },
        ],
        listed: true,
      });
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      expect(
        form.getByText("Atlas's suggestions. Paste your key to see every model OpenAI offers you."),
      ).toBeVisible();

      await user.type(form.getByLabelText("OpenAI key"), OPENAI_KEY);

      expect(await form.findByRole("option", { name: "gpt-6.2-astra" })).toBeInTheDocument();
      expect(offered(form)).toEqual([
        "gpt-6.2-astra",
        "gpt-6-luna (recommended)",
        "gpt-5.6-luna",
        "Another model…",
      ]);
      expect(
        form.getByText(
          "The ones OpenAI serves your key that can call tools, newest first. Atlas tries the one you pick before saving.",
        ),
      ).toBeVisible();
      await user.selectOptions(form.getByRole("combobox", { name: "Model" }), "gpt-6.2-astra");
      await user.click(form.getByRole("button", { name: "Save" }));

      expect(await section.findByText(/OpenAI · gpt-6\.2-astra/)).toBeInTheDocument();
      expect(saves(engine)).toEqual([
        { provider: "openai", model: "gpt-6.2-astra", key: OPENAI_KEY },
      ]);
      const asked = engine.requests.filter((each) => each.method === "model_key.models");
      expect(asked.at(-1)?.params).toEqual({ provider: "openai", key: null });
      expect(document.body.textContent).not.toContain(OPENAI_KEY);
    });

    it("opened again after a key is saved, lists that provider's models with the saved key", async () => {
      const engine = new FakeEngine();
      engine.modelKey.takes.add(OPENAI_KEY);
      engine.modelKey.lists.set("openai", {
        models: [
          { name: "gpt-6.2-astra", shown: null, recommended: false },
          { name: "gpt-6-luna", shown: null, recommended: true },
        ],
        listed: true,
      });
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      expect(offered(form)).toContain("gpt-5.6-luna");
      await user.type(form.getByLabelText("OpenAI key"), OPENAI_KEY);
      await user.click(form.getByRole("button", { name: "Save" }));
      expect(await section.findByText(/OpenAI · gpt-6-luna/)).toBeInTheDocument();

      await railTo(user, "Home");
      await railTo(user, "Settings");
      await user.click(
        within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
          name: "Model",
        }),
      );
      const again = within(await screen.findByRole("form", { name: "Your own key" }));

      expect(await again.findByRole("option", { name: "gpt-6.2-astra" })).toBeInTheDocument();
      expect(offered(again)).toEqual([
        "gpt-6.2-astra",
        "gpt-6-luna (recommended)",
        "Another model…",
      ]);
    });

    it("takes a name the list doesn't have under Another model…, and says plainly when the provider has none", async () => {
      const engine = new FakeEngine();
      engine.modelKey.takes.add(OPENAI_KEY);
      engine.modelKey.missing.add("gpt-6-lunar");
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      await user.type(form.getByLabelText("OpenAI key"), OPENAI_KEY);

      await typeModel(user, form, "gpt-6-lunar");
      await user.click(form.getByRole("button", { name: "Save" }));
      expect(await form.findByRole("alert")).toHaveTextContent(
        "OpenAI has no model named gpt-6-lunar for your key.",
      );
      expect(engine.modelKey.saved).toBeNull();

      await user.clear(form.getByRole("textbox", { name: "Model name" }));
      await user.type(form.getByRole("textbox", { name: "Model name" }), "gpt-6-luna-mini");
      await user.click(form.getByRole("button", { name: "Save" }));
      expect(await section.findByText(/OpenAI · gpt-6-luna-mini/)).toBeInTheDocument();
      expect(form.getByRole("combobox", { name: "Model" })).toHaveValue("gpt-6-luna-mini");
      expect(form.queryByRole("textbox", { name: "Model name" })).toBeNull();
      expect(form.getByLabelText("OpenAI key")).toHaveValue("");
    });

    it("after Save refuses the model, keeps the key and the list so another can be picked", async () => {
      const engine = new FakeEngine();
      engine.modelKey.takes.add(OPENAI_KEY);
      engine.modelKey.missing.add("gpt-6.2-astra");
      engine.modelKey.lists.set("openai", {
        models: [
          { name: "gpt-6.2-astra", shown: null, recommended: false },
          { name: "gpt-6-luna", shown: null, recommended: true },
        ],
        listed: true,
      });
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      await user.type(form.getByLabelText("OpenAI key"), OPENAI_KEY);
      await user.selectOptions(
        form.getByRole("combobox", { name: "Model" }),
        await form.findByRole("option", { name: "gpt-6.2-astra" }),
      );
      await user.click(form.getByRole("button", { name: "Save" }));
      expect(await form.findByRole("alert")).toHaveTextContent(
        "OpenAI has no model named gpt-6.2-astra for your key.",
      );

      expect(offered(form)).toEqual([
        "gpt-6.2-astra",
        "gpt-6-luna (recommended)",
        "Another model…",
      ]);
      await user.selectOptions(form.getByRole("combobox", { name: "Model" }), "gpt-6-luna");
      await user.click(form.getByRole("button", { name: "Save" }));

      expect(await section.findByText(/OpenAI · gpt-6-luna/)).toBeInTheDocument();
      expect(saves(engine).at(-1)).toEqual({
        provider: "openai",
        model: "gpt-6-luna",
        key: OPENAI_KEY,
      });
    });

    it("never sends a key typed for one provider to another provider's list", async () => {
      const engine = new FakeEngine();
      const { user, section } = await openModel(engine);
      const form = within(await section.findByRole("form", { name: "Your own key" }));
      const provider = form.getByRole("combobox", { name: "Provider" });
      const keysSentElsewhere = () =>
        engine.requests.flatMap((request) => {
          if (request.method !== "model_key.models") return [];
          const asked = request.params as RpcMethods["model_key.models"]["params"];
          return asked.provider === "anthropic" ? [] : [asked.key];
        });
      const settled = () => act(() => new Promise((resolve) => setTimeout(resolve, 700)));

      await user.selectOptions(provider, "Anthropic");
      await user.type(form.getByLabelText("Anthropic key"), CLAUDE_KEY);
      await user.selectOptions(provider, "OpenRouter");
      await settled();
      expect(form.getByLabelText("OpenRouter key")).toHaveValue("");
      expect(keysSentElsewhere()).not.toContain(CLAUDE_KEY);

      await user.selectOptions(provider, "Anthropic");
      await user.type(form.getByLabelText("Anthropic key"), CLAUDE_KEY);
      await waitFor(() =>
        expect(engine.requests.map((request) => request.params)).toContainEqual({
          provider: "anthropic",
          key: CLAUDE_KEY,
        }),
      );
      await user.click(form.getByRole("button", { name: "Save" }));
      expect(await form.findByRole("alert")).toHaveTextContent("Anthropic refused that key.");
      await user.selectOptions(provider, "OpenRouter");
      await settled();

      expect(form.getByLabelText("OpenRouter key")).toHaveValue("");
      expect(keysSentElsewhere()).not.toContain(CLAUDE_KEY);
    });
  });
});
