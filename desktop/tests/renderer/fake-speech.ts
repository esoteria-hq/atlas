// Fake speech.* RPC handlers for renderer tests.
import type { RpcMethods, SpeechSettingsView } from "../../src/contract/generated";

type Method = "speech.get" | "speech.save_key" | "speech.remove_key";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

export class FakeSpeech {
  view: SpeechSettingsView = {
    hosted: false,
    model: "parakeet-tdt-0.6b-v3",
    deepgram_key_set: false,
    local_supported: true,
    local_state: "ready",
  };

  readonly handlers: Handlers = {
    "speech.get": (_params, { answer }) => answer({ ...this.view }),
    "speech.save_key": (_params, { answer }) => {
      this.view = { ...this.view, model: "deepgram-nova-3", deepgram_key_set: true };
      answer({ ...this.view });
    },
    "speech.remove_key": (_params, { answer }) => {
      this.view = { ...this.view, model: "parakeet-tdt-0.6b-v3", deepgram_key_set: false };
      answer({ ...this.view });
    },
  };
}
