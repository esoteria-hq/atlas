// Fake speech-to-text RPC handlers for FakeEngine tests.
import type { RpcMethods } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

type Handlers = FakeEngine["handlers"];
type SpeechMethods = "speech.get" | "speech.save_deepgram_key" | "speech.remove_deepgram_key";

export class FakeSpeech {
  view: RpcMethods["speech.get"]["result"] = {
    active_id: "parakeet-tdt-0.6b-v3",
    active_name: "Parakeet v3",
    local_supported: true,
    deepgram_source: null,
    openai_available: false,
  };
  readonly savedKeys: string[] = [];

  readonly handlers: Pick<Handlers, SpeechMethods> = {
    "speech.get": (_params, { answer }) => answer(structuredClone(this.view)),
    "speech.save_deepgram_key": ({ key }, { answer }) => {
      this.savedKeys.push(key);
      this.view = {
        ...this.view,
        active_id: "deepgram-nova-3",
        active_name: "Deepgram Nova-3",
        deepgram_source: "saved",
      };
      answer(structuredClone(this.view));
    },
    "speech.remove_deepgram_key": (_params, { answer }) => {
      const useFallback = this.view.openai_available && !this.view.local_supported;
      this.view = {
        ...this.view,
        active_id: useFallback ? "openai-transcribe" : "parakeet-tdt-0.6b-v3",
        active_name: useFallback ? "OpenAI" : "Parakeet v3",
        deepgram_source: null,
      };
      answer(structuredClone(this.view));
    },
  };
}
