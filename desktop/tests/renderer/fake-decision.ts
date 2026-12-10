// Settings › Models › Decision behind the renderer's typed engine boundary (`decision.*`).
import type { DecisionProviderView, DecisionView, RpcMethods } from "../../src/contract/generated";

type Method = "decision.get" | "decision.choose" | "decision.remove_key";

type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

function defaultProviders(): DecisionProviderView[] {
  return [
    {
      id: "openai",
      name: "OpenAI",
      badge: "Fast & cheap",
      models: ["gpt-5-mini", "gpt-4o-mini", "gpt-4.1-mini"],
      selected_model: "gpt-5-mini",
      key_from: null,
      reuses_language_key: true,
      base_url: "https://api.openai.com/v1",
      is_local: false,
      keys_at: "https://platform.openai.com/api-keys",
      connected: true,
    },
    {
      id: "anthropic",
      name: "Anthropic",
      badge: "Fast & cheap",
      models: ["claude-haiku-4-5", "claude-sonnet-4-5"],
      selected_model: "claude-haiku-4-5",
      key_from: null,
      reuses_language_key: false,
      base_url: "https://api.anthropic.com",
      is_local: false,
      keys_at: "https://console.anthropic.com/settings/keys",
      connected: false,
    },
    {
      id: "perplexity",
      name: "Perplexity",
      badge: "Web-aware",
      models: ["sonar", "sonar-pro"],
      selected_model: "sonar",
      key_from: null,
      reuses_language_key: false,
      base_url: "https://api.perplexity.ai",
      is_local: false,
      keys_at: "https://www.perplexity.ai/settings/api",
      connected: false,
    },
    {
      id: "openrouter",
      name: "OpenRouter",
      badge: "Any model",
      models: ["openai/gpt-4o-mini", "google/gemini-2.5-flash-lite"],
      selected_model: "openai/gpt-4o-mini",
      key_from: null,
      reuses_language_key: false,
      base_url: "https://openrouter.ai/api/v1",
      is_local: false,
      keys_at: "https://openrouter.ai/keys",
      connected: false,
    },
    {
      id: "gemini",
      name: "Google Gemini",
      badge: "Ultra-low cost",
      models: ["gemini-2.5-flash-lite", "gemini-2.5-flash"],
      selected_model: "gemini-2.5-flash-lite",
      key_from: null,
      reuses_language_key: false,
      base_url: "https://generativelanguage.googleapis.com/v1beta",
      is_local: false,
      keys_at: "https://aistudio.google.com/apikey",
      connected: false,
    },
    {
      id: "deepseek",
      name: "DeepSeek",
      badge: "Low cost",
      models: ["deepseek-chat"],
      selected_model: "deepseek-chat",
      key_from: null,
      reuses_language_key: false,
      base_url: "https://api.deepseek.com/v1",
      is_local: false,
      keys_at: "https://platform.deepseek.com/api_keys",
      connected: false,
    },
    {
      id: "typesafe",
      name: "TypeSafe Jev",
      badge: "Specialized classifier",
      models: ["jev-latest"],
      selected_model: "jev-latest",
      key_from: null,
      reuses_language_key: false,
      base_url: "https://api.typesafe.ai/v1/systemone",
      is_local: false,
      keys_at: "https://docs.typesafe.ai",
      connected: false,
    },
    {
      id: "local",
      name: "Local server (Ollama / LM Studio)",
      badge: "Free · private",
      models: ["qwen3:4b", "llama3.2:3b", "ministral-3:3b"],
      selected_model: "qwen3:4b",
      key_from: null,
      reuses_language_key: false,
      base_url: null,
      is_local: true,
      keys_at: null,
      connected: false,
    },
  ];
}

export class FakeDecision {
  view: DecisionView = {
    mode: "none",
    raw_provider: "off",
    active_provider: null,
    active_model: null,
    active_label: "None · Triggers go straight to your Language model",
    base_url: null,
    providers: defaultProviders(),
  };
  refusal: string | null = null;

  readonly handlers: Handlers = {
    "decision.get": (_params, { answer, refuse }) => {
      if (this.refusal) return refuse({ code: -32000, message: this.refusal });
      answer(structuredClone(this.view));
    },
    "decision.choose": ({ provider, model, base_url, key }, { answer, refuse }) => {
      if (this.refusal) return refuse({ code: -32000, message: this.refusal });
      if (provider === "off") {
        this.view = {
          ...this.view,
          mode: "none",
          raw_provider: "off",
          active_provider: null,
          active_model: null,
          active_label: "None · Triggers go straight to your Language model",
          base_url: null,
        };
        return answer(structuredClone(this.view));
      }
      if (provider === "llm" || provider === "auto") {
        this.view = {
          ...this.view,
          mode: "same_as_language",
          raw_provider: provider,
          active_provider: null,
          active_model: null,
          active_label: "Filter with my Language model",
          base_url: null,
        };
        return answer(structuredClone(this.view));
      }
      const target = this.view.providers.find((p) => p.id === provider);
      if (!target) return refuse({ code: -32602, message: "Unknown provider." });
      if (target.is_local) {
        if (!base_url) return refuse({ code: -32602, message: "Enter a valid base URL." });
        target.base_url = base_url;
        target.connected = true;
      } else {
        if (key) {
          target.key_from = "key_file";
          target.connected = true;
        }
        if (!target.connected) {
          return refuse({
            code: -32602,
            message: `Paste your ${target.name} API key before using it for decisions.`,
          });
        }
      }
      const chosenModel = model || target.selected_model;
      target.selected_model = chosenModel;
      if (!target.models.includes(chosenModel)) target.models = [chosenModel, ...target.models];
      this.view = {
        ...this.view,
        mode: "provider",
        raw_provider: provider,
        active_provider: target.id,
        active_model: chosenModel,
        active_label: `${target.name} · ${chosenModel}`,
        base_url: target.is_local ? (target.base_url ?? null) : null,
      };
      answer(structuredClone(this.view));
    },
    "decision.remove_key": ({ provider }, { answer, refuse }) => {
      if (this.refusal) return refuse({ code: -32000, message: this.refusal });
      const target = this.view.providers.find((p) => p.id === provider);
      if (!target) return refuse({ code: -32602, message: "Unknown provider." });
      target.key_from = null;
      target.connected = target.reuses_language_key ?? false;
      if (this.view.active_provider === provider && !target.connected) {
        this.view = {
          ...this.view,
          mode: "none",
          raw_provider: "off",
          active_provider: null,
          active_model: null,
          active_label: "None · Triggers go straight to your Language model",
        };
      }
      answer(structuredClone(this.view));
    },
  };
}
