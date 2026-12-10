// Fake engine handlers for Settings › Models › Video (video.*).
import type {
  CloudVideoProviderId,
  LocalVideoServerView,
  VideoKeyResult,
  VideoMode,
  VideoModelView,
  VideoView,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const INVALID_PARAMS = -32602;
export const GOOD_VIDEO_KEY = "sk-video-works-key";

const model = (
  id: string,
  name: string,
  provider: CloudVideoProviderId,
  title: string,
  mode: VideoMode,
  modelId: string,
  models: string[],
  cannot = "",
): VideoModelView => ({
  id,
  name,
  provider: {
    id: provider,
    name: title,
    keys_at: `https://${provider}.example/keys`,
    key_from: null,
  },
  mode,
  cannot,
  model: modelId,
  models,
});

export class FakeVideo {
  chosen: string | null = null;
  readonly models: VideoModelView[] = [
    model(
      "gemini-3.1-pro",
      "Gemini 3.1 Pro",
      "gemini",
      "Google Gemini",
      "native",
      "gemini-3.1-pro",
      ["gemini-3.1-pro", "gemini-3.8-flash", "gemini-2.5-flash"],
    ),
    model(
      "anthropic-claude-sonnet-5-5",
      "Claude Sonnet 5.5",
      "anthropic",
      "Anthropic",
      "composite",
      "claude-sonnet-5-5",
      ["claude-sonnet-5-5", "claude-opus-5-5"],
      "Watches sampled video frames paired with Atlas's speech transcript.",
    ),
    model(
      "openai-gpt-6-luna",
      "GPT-6 Luna",
      "openai",
      "OpenAI",
      "composite",
      "gpt-6-luna",
      ["gpt-6-luna", "gpt-5.6-luna"],
      "Watches sampled video frames paired with Atlas's speech transcript.",
    ),
  ];
  server: LocalVideoServerView = {
    address: null,
    model: null,
    key_from: null,
    models: ["qwen2.5vl:7b", "qwen3-vl:8b"],
  };

  readonly handlers: Pick<
    FakeEngine["handlers"],
    | "video.get"
    | "video.choose"
    | "video.save_key"
    | "video.test_key"
    | "video.remove_key"
    | "video.save_server"
    | "video.remove_server"
  > = {
    "video.get": (_params, { answer }) => answer(this.view()),
    "video.choose": ({ model: id }, { answer, refuse }) => {
      if (id.startsWith("model-server:")) {
        if (!this.server.address)
          return refuse({ code: INVALID_PARAMS, message: "Connect your local model server." });
        this.chosen = id;
        return answer(this.view());
      }
      const chosen = this.models.find((each) => each.id === id);
      if (!chosen) return refuse({ code: INVALID_PARAMS, message: "No such video model." });
      if (chosen.provider.key_from === null)
        return refuse({ code: INVALID_PARAMS, message: `Add your ${chosen.provider.name} key.` });
      this.chosen = id;
      answer(this.view());
    },
    "video.save_key": ({ provider, key, model: picked }, { answer }) => {
      const target = this.of(provider);
      const typed = key ?? null;
      const works = typed === null ? target?.provider.key_from != null : typed === GOOD_VIDEO_KEY;
      if (works) {
        if (typed !== null) this.keyed(provider, "key_file");
        if (picked && target) {
          const clean = picked.trim();
          target.model = clean;
          target.name = clean;
          target.id = `${provider}:${clean}`;
          this.chosen = target.id;
        } else {
          this.chosen ??= target?.id ?? null;
        }
      }
      answer(this.checked(provider, works));
    },
    "video.test_key": ({ provider, key }, { answer }) => {
      const typed = key ?? null;
      const works =
        typed === null ? this.of(provider)?.provider.key_from != null : typed === GOOD_VIDEO_KEY;
      const { said } = this.checked(provider, works);
      answer({ works, said });
    },
    "video.remove_key": ({ provider }, { answer }) => {
      this.keyed(provider, null);
      if (this.of(provider)?.id === this.chosen) this.chosen = null;
      answer(this.view());
    },
    "video.save_server": ({ address, model: picked }, { answer }) => {
      if (address.includes("unreachable")) {
        return answer({
          works: false,
          said: `Atlas couldn't reach your model server at ${address}.`,
          video: this.view(),
        });
      }
      const cleanAddress = address.endsWith("/v1") ? address : `${address.replace(/\/$/, "")}/v1`;
      this.server.address = cleanAddress;
      this.server.model = picked.trim();
      this.chosen = `model-server:${this.server.model}`;
      answer({
        works: true,
        said: `Connected to ${this.server.model} at ${cleanAddress}.`,
        video: this.view(),
      });
    },
    "video.remove_server": (_params, { answer }) => {
      this.server.address = null;
      this.server.model = null;
      if (this.chosen?.startsWith("model-server:")) this.chosen = null;
      answer(this.view());
    },
  };

  private of(id: CloudVideoProviderId) {
    return this.models.find((each) => each.provider.id === id);
  }

  keyed(id: CloudVideoProviderId, from: "key_file" | "environment" | null): void {
    for (const each of this.models) if (each.provider.id === id) each.provider.key_from = from;
  }

  private checked(id: CloudVideoProviderId, works: boolean): VideoKeyResult {
    const name = this.of(id)?.provider.name ?? id;
    const said = works
      ? `Your ${name} key works.`
      : `${name} refused this key. Check you copied all of it.`;
    return { works, said, video: this.view() };
  }

  private view(): VideoView {
    return structuredClone({ chosen: this.chosen, models: this.models, server: this.server });
  }
}
