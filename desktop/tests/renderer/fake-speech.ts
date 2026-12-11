// The fake engine's Settings › Speech (speech.*): Parakeet v3 on this computer and chosen, Parakeet
// v2 to download, and two cloud services without keys, kept as the engine keeps them. A download
// stays at its start until a test moves it (`received`); a key is taken when it is `GOOD_KEY`.
import type {
  CloudSpeechModelView,
  LocalSpeechModelView,
  SpeechKeyResult,
  SpeechProviderId,
  SpeechView,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const INVALID_PARAMS = -32602;
export const GOOD_KEY = "a-key-that-works";

const local = (
  id: string,
  name: string,
  languages: LocalSpeechModelView["languages"],
  state: LocalSpeechModelView["state"],
): LocalSpeechModelView => ({
  id,
  name,
  languages,
  languages_said: languages === "english" ? "English" : "25 European languages",
  bytes: 700_000_000,
  state,
  received: null,
  total: null,
});

const cloud = (id: string, name: string, provider: SpeechProviderId, title: string) => ({
  id,
  name,
  provider: {
    id: provider,
    name: title,
    keys_at: `https://${provider}.example/keys`,
    key_from: null,
  },
});

export class FakeSpeech {
  chosen = "parakeet-tdt-0.6b-v3";
  language = "auto";
  voice = "aura-2-thalia-en";
  readonly languages = [
    { code: "auto", name: "Auto-detect (multilingual)" },
    { code: "en", name: "English" },
    { code: "es", name: "Spanish" },
  ];
  readonly voices = [
    { id: "aura-2-thalia-en", name: "Thalia", note: "Clear, warm · English" },
    { id: "aura-2-apollo-en", name: "Apollo", note: "Confident, casual · English" },
  ];
  readonly local: LocalSpeechModelView[] = [
    local("parakeet-tdt-0.6b-v2", "Parakeet v2", "english", "missing"),
    local("parakeet-tdt-0.6b-v3", "Parakeet v3", "multilingual", "installed"),
  ];
  readonly cloud: CloudSpeechModelView[] = [
    cloud("deepgram-nova-3", "Nova-3", "deepgram", "Deepgram"),
    cloud("groq-whisper-large-v3-turbo", "Whisper Large v3 Turbo", "groq", "Groq"),
  ];

  readonly handlers: Pick<
    FakeEngine["handlers"],
    | "speech.get"
    | "speech.choose"
    | "speech.download"
    | "speech.cancel"
    | "speech.delete"
    | "speech.save_key"
    | "speech.test_key"
    | "speech.remove_key"
    | "speech.set_preferences"
  > = {
    "speech.get": (_params, { answer }) => answer(this.view()),
    "speech.choose": ({ model }, { answer, refuse }) => {
      const here = this.local.find((each) => each.id === model);
      const keyed = this.cloud.find((each) => each.id === model);
      if (here && here.state !== "installed")
        return refuse({ code: INVALID_PARAMS, message: `Download ${here.name} first.` });
      if (keyed && keyed.provider.key_from === null)
        return refuse({ code: INVALID_PARAMS, message: `Add your ${keyed.provider.name} key.` });
      if (!here && !keyed) return refuse({ code: INVALID_PARAMS, message: "No such model." });
      this.chosen = model;
      answer(this.view());
    },
    "speech.download": ({ model }, { answer }) => {
      this.at(model, { state: "downloading", received: 0, total: 700_000_000 });
      answer(this.view());
    },
    "speech.cancel": ({ model }, { answer }) => {
      this.at(model, { state: "missing", received: null, total: null });
      answer(this.view());
    },
    "speech.delete": ({ model }, { answer, refuse }) => {
      if (model === this.chosen)
        return refuse({ code: INVALID_PARAMS, message: "Choose another model first." });
      this.at(model, { state: "missing", received: null, total: null });
      answer(this.view());
    },
    "speech.save_key": ({ provider, key, model }, { answer, refuse }) => {
      const target = this.cloud.find((each) => each.provider.id === provider);
      const typed = key ?? null;
      if (typed !== null && /\s/.test(typed.trim()))
        return refuse({ code: INVALID_PARAMS, message: "A key has no spaces or line breaks." });
      const works = typed === null ? target?.provider.key_from != null : typed === GOOD_KEY;
      if (works) {
        if (typed !== null) this.keyed(provider, "key_file");
        if (model && target) {
          const clean = model.trim();
          target.model = clean;
          target.name = clean;
          target.id = `${provider}:${clean}`;
          this.chosen = target.id;
        }
      }
      answer(this.checked(provider, works));
    },
    "speech.test_key": ({ provider }, { answer }) =>
      answer(this.checked(provider, this.provider(provider)?.key_from != null)),
    "speech.remove_key": ({ provider }, { answer }) => {
      this.keyed(provider, null);
      if (this.cloud.some((each) => each.id === this.chosen && each.provider.id === provider))
        this.chosen = "parakeet-tdt-0.6b-v3";
      answer(this.view());
    },
    "speech.set_preferences": ({ language, voice }, { answer }) => {
      if (language) this.language = language;
      if (voice) this.voice = voice;
      answer(this.view());
    },
  };

  /** A download moves on: `received` bytes of its total are here; at the total it is installed. */
  received(model: string, bytes: number): void {
    const row = this.local.find((each) => each.id === model);
    if (!row) return;
    if (bytes >= (row.total ?? row.bytes))
      Object.assign(row, { state: "installed", received: null, total: null });
    else row.received = bytes;
  }

  private at(model: string, change: Partial<LocalSpeechModelView>): void {
    const row = this.local.find((each) => each.id === model);
    if (row) Object.assign(row, change);
  }

  private provider(id: SpeechProviderId) {
    return this.cloud.find((each) => each.provider.id === id)?.provider;
  }

  private keyed(id: SpeechProviderId, from: "key_file" | null): void {
    for (const each of this.cloud) if (each.provider.id === id) each.provider.key_from = from;
  }

  private checked(id: SpeechProviderId, works: boolean): SpeechKeyResult {
    const name = this.provider(id)?.name ?? id;
    const said = works ? `Your ${name} key works.` : `${name} refused this key.`;
    return { works, said, speech: this.view() };
  }

  private view(): SpeechView {
    return structuredClone({
      chosen: this.chosen,
      local: this.local,
      cloud: this.cloud,
      language: this.language,
      voice: this.voice,
      languages: this.languages,
      voices: this.voices,
    });
  }
}
