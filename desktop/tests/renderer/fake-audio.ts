// Fake engine handlers for Settings › Models › Audio (Audio understanding: audio.*).
import type {
  AudioKeyResult,
  AudioModelView,
  AudioView,
  CloudAudioProviderId,
  LocalAudioServerView,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const INVALID_PARAMS = -32602;
export const GOOD_AUDIO_KEY = "sk-audio-works-key";

const model = (
  id: string,
  name: string,
  provider: CloudAudioProviderId,
  title: string,
  modelId: string,
  models: string[],
  cannot = "",
): AudioModelView => ({
  id,
  name,
  provider: {
    id: provider,
    name: title,
    keys_at: `https://${provider}.example/keys`,
    key_from: null,
  },
  cannot,
  model: modelId,
  models,
});

export class FakeAudio {
  chosen: string | null = null;
  readonly models: AudioModelView[] = [
    model("gemini-2.5-flash", "Gemini 2.5 Flash", "gemini", "Google Gemini", "gemini-2.5-flash", [
      "gemini-2.5-flash",
      "gemini-3.1-pro",
    ]),
    model("openai-gpt-audio", "GPT Audio", "openai", "OpenAI", "gpt-audio", [
      "gpt-audio",
      "gpt-4o-audio-preview",
    ]),
    model(
      "mistral-voxtral-small-latest",
      "Voxtral Small",
      "mistral",
      "Mistral",
      "voxtral-small-latest",
      ["voxtral-small-latest", "voxtral-mini-latest"],
    ),
  ];
  server: LocalAudioServerView = {
    address: null,
    model: null,
    key_from: null,
    models: ["qwen2.5-omni:7b", "gemma3n:e4b"],
  };

  readonly handlers: Pick<
    FakeEngine["handlers"],
    | "audio.get"
    | "audio.choose"
    | "audio.save_key"
    | "audio.test_key"
    | "audio.remove_key"
    | "audio.save_server"
    | "audio.remove_server"
  > = {
    "audio.get": (_params, { answer }) => answer(this.view()),
    "audio.choose": ({ model: id }, { answer, refuse }) => {
      if (id.startsWith("model-server:")) {
        if (!this.server.address)
          return refuse({ code: INVALID_PARAMS, message: "Connect your local model server." });
        this.chosen = id;
        return answer(this.view());
      }
      const chosen = this.models.find((each) => each.id === id);
      if (!chosen) return refuse({ code: INVALID_PARAMS, message: "No such audio model." });
      if (chosen.provider.key_from === null)
        return refuse({ code: INVALID_PARAMS, message: `Add your ${chosen.provider.name} key.` });
      this.chosen = id;
      answer(this.view());
    },
    "audio.save_key": ({ provider, key, model: picked }, { answer }) => {
      const target = this.of(provider);
      const typed = key ?? null;
      const works = typed === null ? target?.provider.key_from != null : typed === GOOD_AUDIO_KEY;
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
    "audio.test_key": ({ provider, key }, { answer }) => {
      const typed = key ?? null;
      const works =
        typed === null ? this.of(provider)?.provider.key_from != null : typed === GOOD_AUDIO_KEY;
      const { said } = this.checked(provider, works);
      answer({ works, said });
    },
    "audio.remove_key": ({ provider }, { answer }) => {
      this.keyed(provider, null);
      if (this.of(provider)?.id === this.chosen) this.chosen = null;
      answer(this.view());
    },
    "audio.save_server": ({ address, model: picked }, { answer }) => {
      const cleanAddress = address.endsWith("/v1") ? address : `${address.replace(/\/$/, "")}/v1`;
      this.server.address = cleanAddress;
      this.server.model = picked.trim();
      this.chosen = `model-server:${this.server.model}`;
      answer({
        works: true,
        said: `Connected to ${this.server.model} at ${cleanAddress}.`,
        audio: this.view(),
      });
    },
    "audio.remove_server": (_params, { answer }) => {
      this.server.address = null;
      this.server.model = null;
      if (this.chosen?.startsWith("model-server:")) this.chosen = null;
      answer(this.view());
    },
  };

  private of(id: CloudAudioProviderId) {
    return this.models.find((each) => each.provider.id === id);
  }

  keyed(id: CloudAudioProviderId, from: "key_file" | "environment" | null): void {
    for (const each of this.models) if (each.provider.id === id) each.provider.key_from = from;
  }

  private checked(id: CloudAudioProviderId, works: boolean): AudioKeyResult {
    const name = this.of(id)?.provider.name ?? id;
    const said = works
      ? `Your ${name} key works.`
      : `${name} refused this key. Check you copied all of it.`;
    return { works, said, audio: this.view() };
  }

  private view(): AudioView {
    return structuredClone({ chosen: this.chosen, models: this.models, server: this.server });
  }
}
