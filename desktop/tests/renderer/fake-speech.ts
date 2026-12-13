// The fake engine's Settings › Speech (speech.*): Parakeet v3 on this computer and chosen, Parakeet
// v2 to download, two cloud services without keys, and voice-memo TTS (local Kokoro-82M ONNX
// default, optional local TTS server, and Deepgram Aura-2).
import type {
  CloudSpeechModelView,
  LocalSpeechModelView,
  LocalTtsModelView,
  LocalTtsServerView,
  SpeechKeyResult,
  SpeechProviderId,
  SpeechView,
  TtsBackendId,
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
  voice = "af_heart";
  ttsChosen: TtsBackendId = "kokoro-82m-onnx";
  readonly languages = [
    { code: "auto", name: "Auto-detect (multilingual)" },
    { code: "en", name: "English" },
    { code: "es", name: "Spanish" },
  ];
  readonly localVoices = [
    { id: "af_heart", name: "Heart", note: "Warm, natural · US English" },
    { id: "bf_emma", name: "Emma", note: "Warm, polished · UK English" },
  ];
  readonly cloudVoices = [
    { id: "aura-2-thalia-en", name: "Thalia", note: "Clear, warm · English" },
    { id: "aura-2-apollo-en", name: "Apollo", note: "Confident, casual · English" },
  ];
  readonly localTts: LocalTtsModelView = {
    id: "kokoro-82m-onnx",
    name: "Kokoro 82M",
    summary: "Free · Private · English (US & UK)",
    bytes: 133_178_105,
    state: "missing",
    received: null,
    total: null,
    voices: this.localVoices,
  };
  readonly ttsServer: LocalTtsServerView = {
    address: null,
    model: null,
    voice: null,
    models: ["tts-1", "qwen3-tts", "kokoro"],
    key_from: null,
  };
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
    | "speech.tts_choose"
    | "speech.tts_download"
    | "speech.tts_cancel"
    | "speech.tts_delete"
    | "speech.tts_save_server"
    | "speech.tts_remove_server"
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
      if (provider === "deepgram" && this.ttsChosen === "deepgram-aura-2") {
        this.ttsChosen = "kokoro-82m-onnx";
        this.voice = "af_heart";
      }
      answer(this.view());
    },
    "speech.set_preferences": ({ language, voice }, { answer }) => {
      if (language) this.language = language;
      if (voice) {
        this.voice = voice;
        if (this.cloudVoices.some((v) => v.id === voice)) this.ttsChosen = "deepgram-aura-2";
        else if (this.localVoices.some((v) => v.id === voice)) this.ttsChosen = "kokoro-82m-onnx";
      }
      answer(this.view());
    },
    "speech.tts_choose": ({ model }, { answer, refuse }) => {
      if (model === "tts-server" && !this.ttsServer.address)
        return refuse({ code: INVALID_PARAMS, message: "Connect your local TTS server first." });
      if (model === "deepgram-aura-2" && this.provider("deepgram")?.key_from == null)
        return refuse({ code: INVALID_PARAMS, message: "Add your Deepgram key first." });
      if (model === "kokoro-82m-onnx" || model === "tts-server" || model === "deepgram-aura-2") {
        this.ttsChosen = model;
        if (model === "kokoro-82m-onnx" && !this.localVoices.some((v) => v.id === this.voice))
          this.voice = "af_heart";
        if (model === "deepgram-aura-2" && !this.cloudVoices.some((v) => v.id === this.voice))
          this.voice = "aura-2-thalia-en";
        if (model === "tts-server" && this.ttsServer.voice) this.voice = this.ttsServer.voice;
        return answer(this.view());
      }
      refuse({ code: INVALID_PARAMS, message: "Unknown TTS engine." });
    },
    "speech.tts_download": (_params, { answer }) => {
      Object.assign(this.localTts, {
        state: "downloading",
        received: 0,
        total: this.localTts.bytes,
      });
      answer(this.view());
    },
    "speech.tts_cancel": (_params, { answer }) => {
      Object.assign(this.localTts, { state: "missing", received: null, total: null });
      answer(this.view());
    },
    "speech.tts_delete": (_params, { answer }) => {
      Object.assign(this.localTts, { state: "missing", received: null, total: null });
      answer(this.view());
    },
    "speech.tts_save_server": ({ address, model, voice, key }, { answer }) => {
      const works = address.startsWith("http://") || address.startsWith("https://");
      if (works) {
        this.ttsServer.address = address.replace(/\/$/, "");
        this.ttsServer.model = model;
        this.ttsServer.voice = voice;
        if (key) this.ttsServer.key_from = "key_file";
        this.ttsChosen = "tts-server";
        this.voice = voice;
      }
      answer({
        works,
        said: works ? `Connected local TTS server (${model}).` : "Enter a valid http(s) address.",
        speech: this.view(),
      });
    },
    "speech.tts_remove_server": (_params, { answer }) => {
      this.ttsServer.address = null;
      this.ttsServer.model = null;
      this.ttsServer.voice = null;
      this.ttsServer.key_from = null;
      if (this.ttsChosen === "tts-server") {
        this.ttsChosen = "kokoro-82m-onnx";
        this.voice = "af_heart";
      }
      answer(this.view());
    },
  };

  /** A download moves on: `received` bytes of its total are here; at the total it is installed. */
  received(model: string, bytes: number): void {
    const row = this.local.find((each) => each.id === model);
    if (row) {
      if (bytes >= (row.total ?? row.bytes))
        Object.assign(row, { state: "installed", received: null, total: null });
      else row.received = bytes;
      return;
    }
    if (model === this.localTts.id) {
      if (bytes >= (this.localTts.total ?? this.localTts.bytes))
        Object.assign(this.localTts, { state: "installed", received: null, total: null });
      else this.localTts.received = bytes;
    }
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
    const voices = this.ttsChosen === "deepgram-aura-2" ? this.cloudVoices : this.localVoices;
    return structuredClone({
      chosen: this.chosen,
      local: this.local,
      cloud: this.cloud,
      language: this.language,
      voice: this.voice,
      languages: this.languages,
      voices,
      tts: {
        chosen: this.ttsChosen,
        voice: this.voice,
        local: this.localTts,
        server: this.ttsServer,
        cloud: {
          id: "deepgram-aura-2",
          name: "Deepgram Aura-2",
          available: this.provider("deepgram")?.key_from != null,
          voices: this.cloudVoices,
        },
      },
    });
  }
}
